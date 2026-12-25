import json
import logging
import azure.functions as func

app = func.FunctionApp()

@app.blob_trigger(
    arg_name="myblob",
    path="streaming-sink/windows/{name}",
    connection="AzureWebJobsStorage",
    source="EventGrid"
)
def route_streaming_window(myblob: func.InputStream):
    logging.info(f"[TRIGGERED] Processing blob: {myblob.name} ({myblob.length} bytes)")
    raw_text = myblob.read().decode("utf-8").strip()
    if not raw_text:
        return

    for line_num, line in enumerate(raw_text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            logging.error(f"[PARSE_ERROR] Line {line_num} in {myblob.name}: {exc}")
            continue

        category = record.get("category", "UNKNOWN")
        avg_metric = float(record.get("AvgMetricValue", 0.0))
        volume = record.get("EventVolume", 0)
        max_lat = record.get("MaxLatencyMs", 0.0)
        win_end = record.get("WindowEndTime", "N/A")

        if avg_metric < 0:
            logging.warning(
                f"[ALERT][NEGATIVE_SATISFACTION] Category={category} | "
                f"AvgMetricValue={avg_metric:.4f} | EventVolume={volume} | "
                f"MaxLatencyMs={max_lat} | WindowEnd={win_end}"
            )
        else:
            logging.info(
                f"[OK][NORMAL_SATISFACTION] Category={category} | "
                f"AvgMetricValue={avg_metric:.4f} | EventVolume={volume} | "
                f"MaxLatencyMs={max_lat} | WindowEnd={win_end}"
            )