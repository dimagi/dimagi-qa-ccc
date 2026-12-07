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
def _rows(tasks, worker, task_type, status):
    return sum(task_type in row and status in row for row in tasks.worker_row_texts(worker))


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
    completed_before = _rows(tasks, worker_name, task_type, "Complete")
    try:
        tasks.create_task(task_type, worker_name, due_in_days=7)
        tasks.verify_success_message("Task created successfully")
        assert _rows(tasks, worker_name, task_type, "To Do") == 1, (
            f"Expected one pending '{task_type}' row for '{worker_name}' after assigning"
        )
        print(f"STEP [OCS] '{task_type}' assigned to {worker_name}; OCS session started")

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
        def completed():
            tasks.goto_task_list(base_url, org, opp)
            return _rows(tasks, worker_name, task_type, "Complete") > completed_before

        deadline_polls = int(hybrid.get("ocs_completion_polls", 15))
        for attempt in range(deadline_polls):
            if completed():
                break
            connect_page.wait_for_timeout(20000)
        else:
            pytest.fail(
                f"'{task_type}' for '{worker_name}' did not turn Complete after the worker sent "
                f"{hybrid['ocs_done_text']!r} ({deadline_polls} checks, 20s apart)"
            )
        print(f"STEP [OCS] '{task_type}' for {worker_name} verified Complete on web")
    finally:
        tasks.goto_task_list(base_url, org, opp)
        tasks.delete_tasks_for_workers([worker_name])
