# This code 

import csv
import matplotlib.pyplot as plt
import seaborn as sns

CSV_FILE = "allocator_performance_test.csv"

def main():
    times = []
    t_embb, t_urllc, t_mmtc = [], [], []
    a_embb, a_urllc, a_mmtc = [], [], []

    with open(CSV_FILE, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            times.append(float(row["Time_s"]))
            t_embb.append(float(row["Target_eMBB"]))
            t_urllc.append(float(row["Target_uRLLC"]))
            t_mmtc.append(float(row["Target_mMTC"]))
            a_embb.append(float(row["Actual_eMBB"]))
            a_urllc.append(float(row["Actual_uRLLC"]))
            a_mmtc.append(float(row["Actual_mMTC"]))

    sns.set_theme(style="whitegrid")
    plt.figure(figsize=(12, 6))

    # Plot Targets (Dashed) vs Actuals (Solid)
    plt.plot(times, t_embb, 'b--', label='Target eMBB', linewidth=2)
    plt.plot(times, a_embb, 'b-', label='Actual eMBB', alpha=0.7)

    plt.plot(times, t_urllc, 'r--', label='Target uRLLC', linewidth=2)
    plt.plot(times, a_urllc, 'r-', label='Actual uRLLC', alpha=0.7)

    plt.plot(times, t_mmtc, 'g--', label='Target mMTC', linewidth=2)
    plt.plot(times, a_mmtc, 'g-', label='Actual mMTC', alpha=0.7)

    plt.title("Target vs Actual Bandwidth Allocation (Raspberry Pi)", fontsize=14, pad=15)
    plt.xlabel("Time (Seconds)", fontsize=12)
    plt.ylabel("Bandwidth (Mbps)", fontsize=12)
    plt.legend(loc='upper right')
    plt.tight_layout()
    plt.savefig("allocation_accuracy_chart.png", dpi=300)
    plt.show()

if __name__ == "__main__":
    main()