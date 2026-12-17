"""Worker: toma trabajos de la tabla jobs y los ejecuta.

Puede correr en la VM de Oracle, en Cloud Run (job) o en una PC de ALBY: solo
necesita DATABASE_URL y acceso saliente a Internet.
"""
import asyncio
import logging
import signal
from datetime import timedelta

from core.config import get_settings
from core.db import close_pool, open_pool
from worker.handlers import HANDLERS, RetryableError

log = logging.getLogger("alby.worker")


def backoff(attempt: int) -> timedelta:
    return timedelta(seconds=min(30 * 2 ** (attempt - 1), 3600))


async def run_once(worker_id: str, job_types: list[str]) -> bool:
    """Procesa como máximo un trabajo. Devuelve True si había uno."""
    pool = await open_pool()
    async with pool.connection() as conn:
        async with conn.transaction():
            cur = await conn.execute("select * from claim_job(%s, %s)", (worker_id, job_types))
            job = await cur.fetchone()
        if not job:
            return False
        handler = HANDLERS.get(job["type"])
        try:
            if handler is None:
                raise ValueError(f"tipo de trabajo desconocido: {job['type']}")
            async with conn.transaction():
                await handler(conn, job)
                await conn.execute("update jobs set status = 'done', last_error = null where id = %s", (job["id"],))
        except Exception as exc:  # noqa: BLE001 - se registra y se decide si reintentar
            retry = isinstance(exc, RetryableError) and job["attempts"] < job["max_attempts"]
            log.warning("job %s falló (intento %s): %s", job["id"], job["attempts"], exc)
            async with conn.transaction():
                if retry:
                    await conn.execute(
                        "update jobs set status = 'queued', locked_by = null, locked_at = null, "
                        "run_after = now() + %s, last_error = %s where id = %s",
                        (backoff(job["attempts"]), str(exc)[:1000], job["id"]))
                else:
                    await conn.execute("update jobs set status = 'failed', last_error = %s where id = %s",
                                       (str(exc)[:1000], job["id"]))
                    doc_id = (job["payload"] or {}).get("document_id")
                    if doc_id:
                        # La foto se conserva; el documento queda pendiente para reintentar
                        await conn.execute(
                            "update documents set status = 'failed_pending', last_error = %s where id = %s",
                            (str(exc)[:1000], doc_id))
        return True


async def main() -> None:
    s = get_settings()
    types = [t.strip() for t in s.worker_job_types.split(",") if t.strip()]
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    pool = await open_pool()
    log.info("worker %s escuchando %s", s.worker_id, types)
    ticks = 0
    while not stop.is_set():
        if ticks % 150 == 0:
            async with pool.connection() as conn:
                cur = await conn.execute("select requeue_stale_jobs()")
                n = (await cur.fetchone())["requeue_stale_jobs"]
                await conn.commit()
                if n:
                    log.warning("%s trabajos huérfanos devueltos a la cola", n)
        ticks += 1
        if not await run_once(s.worker_id, types):
            try:
                await asyncio.wait_for(stop.wait(), timeout=s.worker_poll_interval_s)
            except TimeoutError:
                pass
    await close_pool()


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(main())


if __name__ == "__main__":
    run()
