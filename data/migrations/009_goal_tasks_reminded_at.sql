-- E0.3 reminders: when the "X min left, done?" message was sent for the current
-- run of a task. NULL = not reminded yet. extend_task resets it, so the task is
-- reminded again near its new end. Lives in the DB so a bot restart never
-- loses or repeats a reminder.
ALTER TABLE goal_tasks ADD COLUMN reminded_at DATETIME;
