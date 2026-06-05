from __future__ import annotations

import argparse
import random
import threading
import time

from pathlib import Path
from typing import Optional

from openpyxl import Workbook, load_workbook

from owon_ag051 import AG051Client, create_transport, parse_number

# Nuevo: para guardar datos en DATA
import json
JSON_PATH = Path("data.json")

ARB_WAVEFORMS = [
    "StairD",
    "StairU",
    "StairUD",
    "Trapezia",
    "RoundHalf",
    "AbsSine",
    "AbsSineHalf",
    "SineTra",
    "SineVer",
    "NegRamp",
    "AttALT",
    "AmpALT",
    "CPulse",
    "PPulse",
    "NPulse",
    "ExpRise",
    "ExpFall",
    "Sinc",
    "Tan",
    "Cot",
]

HEADERS = [
    "timestamp",
    "query_index",
    "current_channel",
    "current_function",
    "channel_output",
    "load",
    "frequency_hz",
    "amplitude_vpp",
    "offset_v",
    "duty_cycle_percent",
    "symmetry_percent",
    "width",
    "built_in_waveform",
    "file_waveform",
    "raw_response",
]

# Nuevo: para guardar datos en DATA
def save_json(parsed):
    amp = parsed.get("amplitude")
    freq = parsed.get("frequency")

    if amp is None or freq is None:
        return

    data = {
        "voltaje": float(amp),
        "frecuencia": float(freq),
        "tipo": parsed.get("built_in_waveform")
        or parsed.get("current_function", "ARB"),
        "hora": time.strftime("%H:%M:%S"),
    }

    try:
        with open(JSON_PATH, "r") as f:
            content = json.load(f)
    except:
        content = []

    content.append(data)

    with open(JSON_PATH, "w") as f:
        json.dump(content[-50:], f)

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Registra consultas del OWON AG051",
    )
    parser.add_argument("--transport", choices=("usb", "serial", "mock"), default="usb")
    parser.add_argument("--timeout", type=float, default=2.0)
    parser.add_argument("--usb-vid", type=lambda text: int(text, 0), default=0x5345)
    parser.add_argument("--usb-pid", type=lambda text: int(text, 0), default=0x1234)
    parser.add_argument("--port", help="Puerto serial")
    parser.add_argument("--baudrate", type=int, default=9600)

    parser.add_argument("--channel", default="CH1")
    parser.add_argument("--query-interval", type=float, default=10.0)
    parser.add_argument("--send-interval", type=float, default=3.0)
    parser.add_argument("--output", type=Path, default=Path("owon_ag051_queries.xlsx"))
    parser.add_argument("--seed", type=int, help="Valor aleatorio")

    parser.add_argument("--frequency-min", type=parse_number, default=10_000.0)
    parser.add_argument("--frequency-max", type=parse_number, default=1_000_000.0)
    parser.add_argument("--amplitude-min", type=parse_number, default=0.5)
    parser.add_argument("--amplitude-max", type=parse_number, default=5.0)
    parser.add_argument("--offset-min", type=parse_number, default=-1.0)
    parser.add_argument("--offset-max", type=parse_number, default=1.0)
    parser.add_argument("--load", default="OFF")

    return parser


def ensure_workbook(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        workbook = load_workbook(path)
        sheet = workbook.active
    else:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Queries"
        sheet.append(HEADERS)
        workbook.save(path)
    if sheet.max_row == 0:
        sheet.append(HEADERS)
        workbook.save(path)
    return workbook, sheet

# Nuevo
def parse_query_lines(lines: list[str]) -> dict[str, str]:
    parsed: dict[str, str] = {}

    key_map = {
        "canal_actual": "current_channel",
        "función_actual": "current_function",
        "funcion_actual": "current_function",

        "ch1_output": "channel_output",
        "ch2_output": "channel_output",

        "carga": "load",

        "frecuencia": "frequency",
        "amplitud": "amplitude",
        "desplazamiento": "offset",

        "ciclo_de_trabajo": "duty_cycle",
        "simetría": "symmetry",
        "simetria": "symmetry",

        #"Ancho de pulso": "width",

        "onda_incorporada": "built_in_waveform",
        "onda_de_archivo": "file_waveform",
    }

    for line in lines:
        if ":" not in line:
            continue

        key, value = line.split(":", 1)

        normalized_key = (
            key.strip()
            .lower()
            .replace(" ", "_")
        )

        normalized_key = key_map.get(normalized_key, normalized_key)

        parsed[normalized_key] = value.strip()

    parsed["raw_response"] = " | ".join(line.strip() for line in lines)

    return parsed


def append_query_row(workbook, sheet, output_path: Path, query_index: int, values: dict[str, str]) -> None:
    row = [
        time.strftime("%Y-%m-%d %H:%M:%S"),
        query_index,
        values.get("current_channel", "N/A"),
        values.get("current_function", ""),
        values.get("ch1_output", values.get("ch2_output", "N/A")),
        values.get("load", ""),
        values.get("frequency", ""),
        values.get("amplitude", ""),
        values.get("offset", ""),
        values.get("duty_cycle", ""),
        values.get("symmetry", "N/A"),
        values.get("width", "N/A"),
        values.get("built-in_waveform", values.get("built_in_waveform", "")),
        values.get("file_waveform", ""),
        values.get("raw_response", ""),
    ]
    sheet.append(row)
    workbook.save(output_path)


def random_arb_settings(rng: random.Random, args: argparse.Namespace) -> dict[str, object]:
    return {
        "channel": args.channel,
        "waveform": rng.choice(ARB_WAVEFORMS),
        "frequency": rng.uniform(args.frequency_min, args.frequency_max),
        "amplitude": rng.uniform(args.amplitude_min, args.amplitude_max),
        "offset": rng.uniform(args.offset_min, args.offset_max),
        "load": args.load,
    }


def run_scheduler(client: AG051Client, args: argparse.Namespace) -> None:
    rng = random.Random(args.seed)
    workbook, sheet = ensure_workbook(args.output)

    lock = threading.Lock()
    stop_event = threading.Event()
    failure: list[BaseException] = []
    failure_lock = threading.Lock()

    def record_failure(exc: BaseException) -> None:
        with failure_lock:
            if not failure:
                failure.append(exc)
        stop_event.set()

    def send_worker() -> None:
        try:
            while not stop_event.is_set():
                settings = random_arb_settings(rng, args)
                with lock:
                    client.configure_arb_builtin(**settings)
                    print(
                        "Enviada onda: "
                        f"{settings['waveform']} freq={settings['frequency']:.6g}Hz "
                        f"amp={settings['amplitude']:.6g}Vpp offset={settings['offset']:.6g}V",
                    )
                if stop_event.wait(args.send_interval):
                    break
        except BaseException as exc:   
            record_failure(exc)

    def query_worker() -> None:
        #query_index = 0
        if sheet.max_row > 1:
            last_value = sheet.cell(row=sheet.max_row, column=2).value

            try:
                query_index = int(last_value)
            except:
                query_index = 0
        else:
            query_index = 0

        try:
            while not stop_event.is_set():
                if stop_event.wait(args.query_interval):
                    break
                with lock:
                    query_index += 1
                    lines = client.query_current_parameters()
                    parsed = parse_query_lines(lines)
                    append_query_row(workbook, sheet, args.output, query_index, parsed)
                    print(f"Registrada consulta {query_index} en {args.output}")
                    save_json(parsed)
        except BaseException as exc:   
            record_failure(exc)

    send_thread = threading.Thread(target=send_worker, name="ag051-send", daemon=True)
    query_thread = threading.Thread(target=query_worker, name="ag051-query", daemon=True)
    send_thread.start()
    query_thread.start()

    try:
        while send_thread.is_alive() or query_thread.is_alive():
            send_thread.join(timeout=0.2)
            query_thread.join(timeout=0.2)
            with failure_lock:
                if failure:
                    raise failure[0]
    except KeyboardInterrupt:
        stop_event.set()
        send_thread.join()
        query_thread.join()
        print("Detenido por el usuario.")
        return

    with failure_lock:
        if failure:
            raise failure[0]


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    transport = create_transport(args)
    with AG051Client(transport) as client:
        run_scheduler(client, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())