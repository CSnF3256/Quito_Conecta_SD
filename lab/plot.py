"""Plot HTTP samples and scenario markers from a lab evidence directory."""
import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def render(directory):
    with (directory / "http.csv").open(encoding="utf-8", newline="") as source:
        samples = list(csv.DictReader(source))
    cases = json.loads((directory / "cases.json").read_text(encoding="utf-8"))
    harness_start = datetime.fromisoformat(samples[0]["at"])

    def offset(row):
        return (datetime.fromisoformat(row["at"]) - harness_start).total_seconds()

    def plot(group, title, name, include_faults=False):
        figure, axes = plt.subplots(figsize=(10, 4.8), layout="constrained")
        cohorts = {
            "2xx": ("#16715d", [row for row in group if 200 <= int(row["status"]) < 300]),
            "4xx": ("#ad6800", [row for row in group if 400 <= int(row["status"]) < 500]),
            "5xx / error de red": ("#bd343c", [row for row in group if int(row["status"]) >= 500 or row["status"] == "0"]),
        }
        for label, (color, rows) in cohorts.items():
            if rows:
                axes.scatter([offset(row) for row in rows], [float(row["duration_ms"]) for row in rows],
                             color=color, label=label, s=15, alpha=.7)
        if include_faults:
            for case in cases:
                if case["case"].endswith("-fallo"):
                    x = offset(case)
                    axes.axvline(x, color="#68808b", linestyle="--")
                    axes.text(x, .96, case["case"], transform=axes.get_xaxis_transform(),
                              va="top", ha="right", rotation=90, fontsize=8)
        axes.grid(alpha=.25)
        axes.set(title=title, xlabel="Segundos desde la primera solicitud", ylabel="Latencia HTTP (ms)", yscale="log")
        axes.legend(loc="lower right")
        figure.savefig(directory / name, dpi=160)
        plt.close(figure)

    scenarios = [row for row in samples if row["phase"] != "P10"]
    load = [row for row in samples if row["phase"] == "P10"]
    if scenarios:
        plot(scenarios, "Latencia HTTP y fallos inducidos", "fallos.png", include_faults=True)
    if load:
        plot(load, "Latencia de consulta durante la prueba de carga", "carga.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    render(parser.parse_args().directory)
