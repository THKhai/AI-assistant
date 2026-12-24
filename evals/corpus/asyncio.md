# asyncio and blocking calls
An asyncio event loop runs on one thread. If an async handler calls a blocking function, such as a synchronous HTTP request to an LLM, every other task waits until it returns. asyncio.to_thread runs the blocking function in a worker thread and lets the loop continue, similar to Task.Run in C#.
