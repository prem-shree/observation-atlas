import asyncio

from atlas_api.cache import cached_json


async def test_simultaneous_identical_requests_run_one_query(redis):
    runs = 0

    async def build():
        nonlocal runs
        runs += 1
        await asyncio.sleep(0.05)
        return {"n": runs}
    first = asyncio.create_task(cached_json(redis, "k", 5, build))
    others = [asyncio.create_task(cached_json(redis, "k", 5, build)) for _ in range(9)]
    await asyncio.sleep(0.02)
    first.cancel()  # one client leaving must not fail the rest
    assert [r[0] for r in await asyncio.gather(*others)] == [b'{"n":1}'] * 9 and runs == 1
    assert await cached_json(redis, "k", 5, build) == (b'{"n":1}', True)


async def test_a_failed_query_is_not_remembered(redis):
    async def bad():
        raise RuntimeError("db")
    for _ in range(2):
        try:
            await cached_json(redis, "bad", 5, bad)
            raise AssertionError("should fail")
        except RuntimeError:
            pass
    await asyncio.sleep(0)

    async def good():
        return 1
    assert (await cached_json(redis, "bad", 5, good))[0] == b"1"
