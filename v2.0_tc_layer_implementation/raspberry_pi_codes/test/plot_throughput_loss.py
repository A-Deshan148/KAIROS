import csv
import matplotlib.pyplot as plt
import seaborn as sns

CSV_FILE = "throughput_packetloss_results.csv"

def main():
    times = []
    actual_throughputs = []
    losses = []
    
    with open(CSV_FILE, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            times.append(float(row["Time_s"]))
            actual_throughputs.append(float(row["Actual_Throughput_Mbps"]))
            losses.append(float(row["Packet_Loss_Percent"]))

    sns.set_theme(style="whitegrid")
    
    # Plot 1: Throughput over Time
    plt.figure(figsize=(10, 5))
    plt.plot(times, actual_throughputs, color='b', marker='.', linestyle='-')
    plt.title("Actual Throughput Over Time", fontsize=14)
    plt.xlabel("Time (s)", fontsize=12)
    plt.ylabel("Throughput (Mbps)", fontsize=12)
    plt.tight_layout()
    plt.savefig("throughput_over_time.png", dpi=300)
    plt.show()
    
    # Plot 2: Packet Loss vs Throughput
    # We plot loss against actual throughput to see where the Pi starts dropping packets
    plt.figure(figsize=(10, 5))
    plt.plot(actual_throughputs, losses, color='r', marker='o', linestyle='')
    plt.title("Packet Loss vs. Actual Throughput", fontsize=14)
    plt.xlabel("Actual Throughput (Mbps)", fontsize=12)
    plt.ylabel("Packet Loss (%)", fontsize=12)
    plt.tight_layout()
    plt.savefig("packet_loss_vs_throughput.png", dpi=300)
    plt.show()

if __name__ == "__main__":
    main()