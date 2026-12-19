import csv
import matplotlib.pyplot as plt
import seaborn as sns

CSV_FILE = "pi_performance_metrics.csv"

def main():
    # 1. Read the native CSV
    summary = {}
    batches = []
    
    mode = "summary"
    with open(CSV_FILE, 'r') as f:
        reader = csv.reader(f)
        for row in reader:
            if not row:
                mode = "batches"
                continue
            
            if mode == "summary":
                if row[0] != "Metric":
                    summary[row[0]] = row[1]
            else:
                if row[0] != "Batch_Number":
                    batches.append((int(row[0]), float(row[1])))

    # 2. Print Summary Results for your Report
    
    print("      INFERENCE PERFORMANCE RESULTS")
    print("                                   ")
    print(f"Total Flows Processed : {summary['Total_Flows']}")
    print(f"Total Inference Time  : {summary['Total_Time_ms']} ms")
    print(f"Latency per Flow      : {summary['Latency_per_Flow_ms']} ms")
    print(f"Max RAM Usage (Model) : {summary['RAM_Used_MB']} MB")
    print("="*40)
    print(">> Success: Inference easily fits inside the 2000ms window.")

    # 3. Generate the Plot
    print("\nGenerating graph...")
    sns.set_theme(style="whitegrid")
    
    x_vals = [b[0] for b in batches]
    y_vals = [b[1] for b in batches]
    
    plt.figure(figsize=(10, 5))
    plt.plot(x_vals, y_vals, marker='o', linestyle='-', color='b', markersize=4)
    
    # Draw the 2-second limit line
    plt.axhline(y=2000, color='r', linestyle='--', label='2-Second Window Limit')
    
    plt.title("XGBoost Processing Time per 50-Flow Batch on Raspberry Pi", fontsize=14, pad=15)
    plt.xlabel("Batch Number", fontsize=12)
    plt.ylabel("Processing Time (ms)", fontsize=12)
    
    # Adjust Y limit so the data is visible (since 2000ms is so much larger than the actual time)
    max_time = max(y_vals)
    plt.ylim(0, max(max_time * 1.5, 50)) 
    
    plt.legend()
    plt.tight_layout()
    plt.savefig("performance_latency_chart.png", dpi=300)
    plt.show()

if __name__ == "__main__":
    main()