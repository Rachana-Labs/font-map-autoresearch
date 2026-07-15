# prepare.py (LOCKED EVALUATION HARNESS)
import csv
import datetime
import os
import sys

import Levenshtein
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HISTORY_FILE = os.path.join(os.path.dirname(__file__), "score_history.csv")
PLOT_FILE = os.path.join(os.path.dirname(__file__), "progress.png")


def load_datasets():
    # Points directly to dataset.txt instead of dataset.json
    txt_path = os.path.join(os.path.dirname(__file__), "dataset.txt")

    if not os.path.exists(txt_path):
        print(f"CRASH: 'dataset.txt' not found at {txt_path}!")
        print("Please ensure your dataset.txt file is in the same directory as prepare.py.")
        sys.exit(1)

    with open(txt_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Split file by chunks using the header identifier
    chunks = content.split("=== SAMPLE ")[1:]
    visible_set = []
    hidden_set = []

    for chunk in chunks:
        if not chunk.strip():
            continue

        lines = chunk.strip().split("\n")
        # Extract the sample ID (e.g., "V_003")
        sample_id = lines[0].split(" ===")[0].strip()

        category = ""
        preeti = ""
        unicode_str = ""

        current_marker = None
        preeti_lines = []
        unicode_lines = []

        # Parse the plain text block line-by-line
        for line in lines[1:]:
            clean_line = line.strip()
            if clean_line == "=== END ===":
                break

            if clean_line.startswith("[CATEGORY]"):
                category = clean_line.replace("[CATEGORY]", "").strip()
                current_marker = "CATEGORY"
            elif clean_line.startswith("[PREETI]"):
                current_marker = "PREETI"
            elif clean_line.startswith("[UNICODE]"):
                current_marker = "UNICODE"
            else:
                if current_marker == "PREETI":
                    preeti_lines.append(line)
                elif current_marker == "UNICODE":
                    unicode_lines.append(line)

        # Reconstruct the string values cleanly
        preeti = "\n".join(preeti_lines).strip()
        unicode_str = "\n".join(unicode_lines).strip()

        item = {
            "id": sample_id,
            "category": category,
            "preeti": preeti,
            "unicode": unicode_str
        }

        # Route dataset partitions automatically based on prefixes
        if sample_id.upper().startswith("V"):
            visible_set.append(item)
        elif sample_id.upper().startswith("H"):
            hidden_set.append(item)

    if not visible_set or not hidden_set:
        print(f"CRASH: Parsed {len(visible_set)} Visible and {len(hidden_set)} Hidden blocks. Check your dataset.txt!")
        sys.exit(1)

    return visible_set, hidden_set


def calculate_cer(ref, hyp):
    if not ref: return 1.0 if hyp else 0.0
    return Levenshtein.distance(ref, hyp) / len(ref)


def log_score(avg_visible, avg_hidden, total_score):
    """Append this run's scores to a CSV history file, one row per run."""
    is_new_file = not os.path.exists(HISTORY_FILE)

    # iteration number = however many rows already logged, + 1
    iteration = 1
    if not is_new_file:
        with open(HISTORY_FILE, "r", newline="", encoding="utf-8") as f:
            iteration = sum(1 for _ in csv.reader(f)) - 1 + 1  # minus header, plus this run
            if iteration < 1:
                iteration = 1

    with open(HISTORY_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new_file:
            writer.writerow(["iteration", "timestamp", "visible_cer", "hidden_cer", "total_cer"])
        writer.writerow([
            iteration,
            datetime.datetime.now().isoformat(timespec="seconds"),
            f"{avg_visible:.6f}",
            f"{avg_hidden:.6f}",
            f"{total_score:.6f}",
        ])
    return iteration


def plot_progress():
    """Read the full score history and (re)draw a line chart of CER over iterations."""
    if not os.path.exists(HISTORY_FILE):
        return

    iterations, visible, hidden, total = [], [], [], []
    with open(HISTORY_FILE, "r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            iterations.append(int(row["iteration"]))
            visible.append(float(row["visible_cer"]))
            hidden.append(float(row["hidden_cer"]))
            total.append(float(row["total_cer"]))

    if not iterations:
        return

    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(iterations, visible, marker="o", label="Visible CER", color="#4C9AFF", linewidth=1.5)
    ax.plot(iterations, hidden, marker="o", label="Hidden CER", color="#DE350B", linewidth=1.5)
    ax.plot(iterations, total, marker="o", label="Total (weighted)", color="#172B4D", linewidth=2.2)

    ax.set_xlabel("Iteration")
    ax.set_ylabel("Character Error Rate (lower is better)")
    ax.set_title("Preeti → Unicode conversion: CER over agent iterations")
    ax.set_ylim(bottom=0)
    ax.grid(True, alpha=0.3)
    ax.legend()

    # Annotate the most recent point on each line so the current run is easy to read at a glance.
    for series, color in ((visible, "#4C9AFF"), (hidden, "#DE350B"), (total, "#172B4D")):
        ax.annotate(f"{series[-1]:.4f}", (iterations[-1], series[-1]),
                    textcoords="offset points", xytext=(6, 4), fontsize=9, color=color)

    fig.tight_layout()
    fig.savefig(PLOT_FILE, dpi=150)
    plt.close(fig)


def run_evaluation():
    # Load data dynamically from dataset.txt
    VISIBLE_CORPUS, HIDDEN_CORPUS = load_datasets()

    try:
        import mapper
        mapper = mapper.AutoresearchMapper()
    except Exception as e:
        print(f"CRASH: Code failed to compile or import train.py: {e}")
        sys.exit(1)

    print(f"--- EVALUATING {len(VISIBLE_CORPUS)} VISIBLE SAMPLES ---")
    visible_f_cer = 0
    for case in VISIBLE_CORPUS:
        pred_uni = mapper.preeti_to_unicode(case["preeti"])
        cer = calculate_cer(case["unicode"], pred_uni)
        visible_f_cer += cer

        if cer > 0:
            print(f"FAIL [ID: {case.get('id', 'N/A')} - Category: {case.get('category', 'unknown')}]")
            print(f"     Input (Preeti):  {case['preeti']}")
            print(f"     Expected (Uni):  {case['unicode']}")
            print(f"     Agent Got (Uni): {pred_uni}")
            print(f"     Distance Error:  {cer:.4f}\n")

    # Evaluate Hidden Set silently
    hidden_f_cer = sum(calculate_cer(c["unicode"], mapper.preeti_to_unicode(c["preeti"])) for c in HIDDEN_CORPUS)

    avg_visible = visible_f_cer / len(VISIBLE_CORPUS)
    avg_hidden = hidden_f_cer / len(HIDDEN_CORPUS)

    total_score = (avg_visible * 0.3) + (avg_hidden * 0.7)

    iteration = log_score(avg_visible, avg_hidden, total_score)
    plot_progress()
    print(f"Progress chart updated: {PLOT_FILE} (iteration {iteration}, history: {HISTORY_FILE})")

    print(f"SCORE_START|VISIBLE_CER:{avg_visible:.4f}|HIDDEN_CER:{avg_hidden:.4f}|TOTAL:{total_score:.6f}|SCORE_END")


if __name__ == "__main__":
    run_evaluation()