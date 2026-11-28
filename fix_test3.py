with open("tests/contract/test_task_manager.py", "r", encoding="utf-8") as f:
    content = f.read()

old_test = """    @pytest.mark.asyncio
    async def test_high_priority_executes_before_low(self):
        \"\"\"5 low-priority + 1 high-priority -> high executes first.\"\"\"
        config = create_task_config()

        manager = TaskManager(config)
        # Enable accepting before starting workers so we can queue all tasks first
        manager._accepting = True

        execution_order = []
        start_barrier = asyncio.Event()

        async def make_task(name, priority):
            async def task():
                await start_barrier.wait()
                execution_order.append(name)
                await asyncio.sleep(0.01)
                return name

            return Task(coro=task(), priority=priority, task_id=name)

        # Create all task objects first
        low_task_objs = [await make_task(f"low_{i}", Priority.LOW) for i in range(5)]
        high_task_obj = await make_task("high_1", Priority.HIGH)

        # Debug: check priorities
        for t in low_task_objs:
            print(f"Low task {t.task_id}: priority={t.priority.value}")
        print(f"High task {high_task_obj.task_id}: priority={high_task_obj.priority.value}")

        # Submit all tasks concurrently so they are all queued before workers start
        low_coros = [manager.submit_task(t) for t in low_task_objs]
        high_coro = manager.submit_task(high_task_obj)
        await asyncio.gather(*low_coros, high_coro)

        # Debug: check queue state
        print(f"Queue heap size: {len(manager._queue._heap)}")
        for i, (neg_pri, seq, task) in enumerate(manager._queue._heap):
            print(f"  Heap[{i}]: priority={-neg_pri}, seq={seq}, task_id={task.task_id}")

        # Now start workers - they will pop high priority task first
        await manager._worker_pool.start()
        manager._is_running = True

        # Release all tasks to execute
        start_barrier.set()

        # Wait for all to complete
        await asyncio.sleep(0.5)
        await manager.shutdown(cancel_queued=False)

        # High priority should execute first
        print(f"Execution order: {execution_order}")
        assert execution_order[0] == "high_1\""""

new_test = """    @pytest.mark.asyncio
    async def test_high_priority_executes_before_low(self):
        \"\"\"5 low-priority + 1 high-priority -> high executes first.\"\"\"
        config = create_task_config()

        manager = TaskManager(config)
        # Enable accepting before starting workers so we can queue all tasks first
        manager._accepting = True

        execution_order = []
        start_barrier = asyncio.Event()

        async def make_task(name, priority):
            async def task():
                await start_barrier.wait()
                execution_order.append(name)
                await asyncio.sleep(0.01)
                return name

            return Task(coro=task(), priority=priority, task_id=name)

        # Create all task objects first
        low_task_objs = [await make_task(f"low_{i}", Priority.LOW) for i in range(5)]
        high_task_obj = await make_task("high_1", Priority.HIGH)

        # Submit all tasks concurrently, passing priority explicitly to avoid
        # submit() overwriting Task.priority with default Priority.NORMAL
        low_coros = [manager.submit(t, priority=t.priority) for t in low_task_objs]
        high_coro = manager.submit(high_task_obj, priority=high_task_obj.priority)
        await asyncio.gather(*low_coros, high_coro)

        # Now start workers - they will pop high priority task first
        await manager._worker_pool.start()
        manager._is_running = True

        # Release all tasks to execute
        start_barrier.set()

        # Wait for all to complete
        await asyncio.sleep(0.5)
        await manager.shutdown(cancel_queued=False)

        # High priority should execute first
        assert execution_order[0] == "high_1\""""

content = content.replace(old_test, new_test)

with open("tests/contract/test_task_manager.py", "w", encoding="utf-8") as f:
    f.write(content)

print("Done")
