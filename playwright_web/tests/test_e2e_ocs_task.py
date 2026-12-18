import pytest

from flows.olp_setup import PM_ORG
from flows.tasking_static import login_to_connect, require_hybrid_opp
from pages.connect_assigned_tasks_page import ConnectAssignedTasksPage
from pages.connect_task_types_page import ConnectTaskTypesPage
from pages.connect_workers_page import ConnectWorkersPage
from utils.skips import skip_needs_data


# Drives a real device via a BrowserStack Maestro build, like
# test_e2e_relearn_lifecycle.py, and shares its worker and opportunity. Not on_demand,
# for the same reason as that test.
def test_e2e_ocs_task(page, test_data, config, settings):
    """An Open Chat Studio task, assigned on web and finished in the chat on a device.

    1. WEB: the OCS task type exists for this environment's chatbot (created once if
       missing; the chatbot list comes through the PM's linked OCS account).
    2. WEB: assign it to the worker - Connect starts the chatbot (trigger_bot), so
       "Task created successfully" means OCS accepted the session.
    3. DEVICE: "Open Conversation" on the app home screen opens the bot's channel;
       the bot's first message is there; the worker sends the bot's done phrase.
    4. WEB: the bot called Connect's task-completion API - the task reads Complete.

    A task left pending would block the worker's deliveries (and the re-learn test
    on the same worker), so it is deleted whatever happens.
    """
    hybrid = require_hybrid_opp(test_data, config)
    chatbot_id = hybrid.get("ocs_chatbot_id")
    if not chatbot_id:
        skip_needs_data(f"No OCS chatbot configured for env '{config.env}' (TASKING_HYBRID.ocs_chatbot_id)")
    base_url = config.get("connect_url")
    org, opp = hybrid["org"], hybrid["opp_id"]
    task_type = hybrid["ocs_task_type"]

    from flows.mobile_runner import env_by_flow, run_flows

    worker = env_by_flow([hybrid["flow_ocs"]], config.env)[hybrid["flow_ocs"]]
    worker_name = worker["USERNAME"]

    connect_page = login_to_connect(page, config, settings, PM_ORG)
    task_types = ConnectTaskTypesPage(connect_page)
    tasks = ConnectAssignedTasksPage(connect_page)
    workers = ConnectWorkersPage(connect_page)
    workers.wait_for_worker_in_list(base_url, org, opp, worker["PHONE_NUMBER"])

    # --- 1. WEB: the OCS task type ---
    task_types.goto_task_types(base_url, org, opp)
    if task_types.row_exists(task_type):
        print(f"STEP [OCS] Task type '{task_type}' already exists")
    else:
        task_types.add_ocs_task_type(
            chatbot_id, task_type, "Automation: chat with the bot and send its done phrase."
        )
        task_types.goto_task_types(base_url, org, opp)
        task_types.verify_row_present(task_type)
        print(f"STEP [OCS] Task type '{task_type}' created for chatbot {chatbot_id}")

    # --- 2. WEB: assign it; Connect starts the bot ---
    tasks.goto_task_list(base_url, org, opp)
    tasks.verify_page_loaded()
    # Nothing else pending: an earlier run's leftover would make this assignment a
    # duplicate, and a pending re-learn task would compete for the job card.
    tasks.delete_tasks_for_workers([worker_name])
    try:
        tasks.create_task(task_type, worker_name, due_in_days=7)
        tasks.verify_success_message("Task created successfully")
        # Follow this one task by id. Counting the worker's Complete rows does not
        # work: the list is 20 rows a page, newest first, and this worker has 20+
        # completed rows, so the count stays flat even when the new task completes.
        task_id = tasks.pending_task_id(worker_name, task_type)
        print(f"STEP [OCS] '{task_type}' (task {task_id}) assigned to {worker_name}; OCS session started")

        # --- 3. DEVICE: open the conversation and finish the task in the chat ---
        env = {
            # Same worker and opportunity values the re-learn test passes.
            **worker,
            "OPPORTUNITY": hybrid.get("opportunity_name") or "",
            "DONE_TEXT": hybrid["ocs_done_text"],
        }
        summary = run_flows(flows=[hybrid["flow_ocs"]], env=env, reports=False, app_env=config.env)
        print(f"STEP [OCS] {hybrid['flow_ocs']} -> {summary['status']} ({summary['build_url']})")
        assert summary["status"] == "SUCCESS", (
            f"Mobile flow {hybrid['flow_ocs']} did not pass: {summary['passed']} passed / "
            f"{summary['failed']} failed - see {summary['build_url']}"
        )

        # --- 4. WEB: the bot completed the task ---
        deadline_polls = int(hybrid.get("ocs_completion_polls", 15))
        status = ""
        for attempt in range(deadline_polls):
            # Newest first, so the task created above stays on the first page.
            tasks.goto_task_list(base_url, org, opp)
            status = tasks.task_status(task_id)
            if status == "Complete":
                break
            connect_page.wait_for_timeout(20000)
        else:
            pytest.fail(
                f"'{task_type}' (task {task_id}) for '{worker_name}' did not turn Complete after "
                f"the worker sent {hybrid['ocs_done_text']!r} ({deadline_polls} checks, 20s apart); "
                f"last status: {status or 'row not on first page'}"
            )
        print(f"STEP [OCS] '{task_type}' for {worker_name} verified Complete on web")
    finally:
        tasks.goto_task_list(base_url, org, opp)
        tasks.delete_tasks_for_workers([worker_name])
