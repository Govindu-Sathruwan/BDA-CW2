import asyncio
import json
import os
import random
import signal
import time
from datetime import datetime, timedelta, timezone
import pandas as pd
from azure.eventhub import EventData
from azure.eventhub.aio import EventHubProducerClient

CONNECTION_STR = os.environ["EVENTHUB_CONNECTION_STR"]
EVENTHUB_NAME = "electronics-clickstream"
CSV_PATH = "consumer_electronics_sales_data.csv"

SEED = 42
EVENTS_PER_SEC = 15       
DURATION_SEC = 90         
REPLAY_START_UTC = datetime.now(timezone.utc)

shutdown_requested = False

def _handle_shutdown(signum, frame):
    global shutdown_requested
    shutdown_requested = True
    print("\n[SHUTDOWN] Graceful stop signal received. Flushing remaining events...")

signal.signal(signal.SIGINT, _handle_shutdown)
signal.signal(signal.SIGTERM, _handle_shutdown)

def build_odd_event(seq_id: int, row: dict, rng: random.Random, elapsed_sec: float) -> dict:
    # Deterministic simulated event_type and latency_ms
    event_type = rng.choices(["view", "cart", "purchase"], weights=[0.65, 0.25, 0.10], k=1)[0]
    latency_ms = round(rng.uniform(45.0, 480.0), 2)
    
    # Required Track ODD formula: (CustomerSatisfaction - 3) / 2 -> [-1.0, 1.0]
    satisfaction = float(row["CustomerSatisfaction"])
    metric_value = round((satisfaction - 3.0) / 2.0, 4)
    
    # Timestamp generated deterministically from recorded replay-start time
    event_ts = REPLAY_START_UTC + timedelta(seconds=elapsed_sec)
    
    return {
        # 7 compulsory contract fields (Section 2.4)
        "event_id": f"odd-sim-{SEED}-{seq_id:06d}",
        "product_id": str(row["ProductID"]),
        "category": str(row["ProductCategory"]),
        "event_type": event_type,
        "metric_value": metric_value,
        "latency_ms": latency_ms,
        "event_timestamp": event_ts.isoformat(),
        # Explicit provenance & replay-time documentation (Section 2.4 & Task 2.1)
        "data_origin": "SYNTHETIC_SIMULATED_FROM_KAGGLE_ODD",
        "replay_start_timestamp": REPLAY_START_UTC.isoformat(),
        "replay_offset_sec": round(elapsed_sec, 3)
    }

async def send_with_retry(producer: EventHubProducerClient, batch, max_retries: int = 3):
    for attempt in range(1, max_retries + 1):
        try:
            await producer.send_batch(batch)
            return True
        except Exception as exc:
            print(f"[ERROR] Send failed (attempt {attempt}/{max_retries}): {exc}")
            if attempt == max_retries:
                return False
            await asyncio.sleep(0.5 * attempt)

async def main():
    rng = random.Random(SEED)
    df = pd.read_csv(CSV_PATH)
    records = df.to_dict(orient="records")

    producer = EventHubProducerClient.from_connection_string(
        conn_str=CONNECTION_STR,
        eventhub_name=EVENTHUB_NAME
    )

    total_sent = 0
    failed_batches = 0
    t_start = time.perf_counter()

    print(f"Starting Track ODD producer | Seed={SEED} | Rate={EVENTS_PER_SEC} events/s | ReplayStart={REPLAY_START_UTC.isoformat()}")

    async with producer:
        for sec in range(DURATION_SEC):
            if shutdown_requested:
                break
            tick_start = time.perf_counter()
            batch = await producer.create_batch()

            for _ in range(EVENTS_PER_SEC):
                row = rng.choice(records)
                elapsed_now = time.perf_counter() - t_start
                event_dict = build_odd_event(total_sent + 1, row, rng, elapsed_now)
                if total_sent == 0:
                    print(f"\n[SAMPLE EVENT JSON]\n{json.dumps(event_dict, indent=2)}\n")
                try:
                    batch.add(EventData(json.dumps(event_dict)))
                    total_sent += 1
                except ValueError:
                    ok = await send_with_retry(producer, batch)
                    if not ok:
                        failed_batches += 1
                    batch = await producer.create_batch()
                    batch.add(EventData(json.dumps(event_dict)))
                    total_sent += 1

            ok = await send_with_retry(producer, batch)
            if not ok:
                failed_batches += 1

            elapsed = time.perf_counter() - t_start
            actual_rate = total_sent / elapsed if elapsed > 0 else 0.0
            print(f"[Sec {sec+1:02d}/{DURATION_SEC}] Sent={total_sent} | Rate={actual_rate:.2f} events/s | FailedBatches={failed_batches}")

            sleep_for = max(0.0, 1.0 - (time.perf_counter() - tick_start))
            await asyncio.sleep(sleep_for)

    print(f"\nProducer finished cleanly. Total sent: {total_sent} | Failed batches: {failed_batches}")

if __name__ == "__main__":
    asyncio.run(main())