"""Regression tests for SDK task decorator sync/async support."""
import asyncio
import pytest
from src.sdk.decorators import task


class TestTaskDecorator:
    def test_async_task_executes_normally(self):
        @task(name="async-task", timeout=2)
        async def handler(x: int) -> int:
            await asyncio.sleep(0.01)
            return x * 2

        async def run():
            assert await handler(7) == 14
        asyncio.run(run())

    def test_sync_task_offloaded_and_returns(self):
        @task(name="sync-task", timeout=2)
        def handler(x: int) -> int:
            import time as t
            t.sleep(0.05)
            return x + 10

        async def run():
            assert await handler(5) == 15
        asyncio.run(run())

    def test_sync_task_respects_timeout(self):
        @task(name="slow-sync", timeout=0.1)
        def slow():
            import time as t
            t.sleep(30)

        async def run():
            with pytest.raises(TimeoutError, match="slow-sync timed out"):
                await slow()
        asyncio.run(run())

    def test_task_config_preserved_for_both(self):
        @task(name="a", retries=2)
        async def a():
            pass

        @task(name="s", retries=3)
        def s():
            pass

        assert a.__task_config__["retries"] == 2
        assert s.__task_config__["retries"] == 3
        assert asyncio.iscoroutinefunction(a)
        assert asyncio.iscoroutinefunction(s)  # wrapper is async
