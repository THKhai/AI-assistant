# LangGraph human in the loop
LangGraph models an agent as a graph of nodes that share a state. Calling interrupt() inside a node pauses the run and returns control to the caller, for example to ask a human to approve an action. A checkpointer such as SqliteSaver stores the state after every step under a thread_id, so the run can be resumed later with Command(resume=value), even after a restart.
