# this code evaluates ml model performance and plots feature importance and confusion matrix
# place the model files in the same directory

import pandas as pd
import numpy as np
import joblib
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.metrics import classification_report, confusion_matrix, accuracy_score

# --- 1. CONFIGURATION ---
CSV_FILE = "val.csv" # Update this if your file is named differently
MODEL_PATH = "slice_classifier_xgb.pkl" # Update if running locally
ENCODER_PATH = "label_encoder.pkl"

# These must exactly match the features used in live_classifier.py
FEATURE_COLS = [
    "num_packets", "duration_s", "total_bytes", "throughput_mbps",
    "packet_rate_pps", "pkt_size_mean", "pkt_size_std",
    "pkt_size_min", "pkt_size_max",
    "iat_mean_ms", "iat_std_ms", "iat_min_ms", "iat_max_ms",
    "protocol",
]

def main():
    print("[1] Loading model and data...")
    model = joblib.load(MODEL_PATH)
    le = joblib.load(ENCODER_PATH)
    
    # Load the CSV
    df = pd.read_csv(CSV_FILE)
    
    # Drop rows with missing values in our feature columns just in case
    df = df.dropna(subset=FEATURE_COLS)
    
    print(f"Loaded {len(df)} flows from {CSV_FILE}")
    print(f"Actual Slice Distribution:\n{df['slice_label'].value_counts()}\n")

    # --- 2. RUN INFERENCE ---
    print("[2] Running model inference...")
    X = df[FEATURE_COLS].values
    y_true_labels = df["slice_label"].values
    
    # Predict
    preds_encoded = model.predict(X)
    y_pred_labels = le.inverse_transform(preds_encoded)
    
    # --- 3. CALCULATE METRICS ---
    print("[3] Calculating metrics...")
    
    # Accuracy
    acc = accuracy_score(y_true_labels, y_pred_labels)
    print(f"\n=== Overall Accuracy: {acc * 100:.2f}% ===\n")
    
    # Classification Report (Precision, Recall, F1)
    report = classification_report(y_true_labels, y_pred_labels, labels=["embb", "urllc", "mmtc"])
    print("=== Classification Report ===")
    print(report)
    
    # Confusion Matrix
    cm = confusion_matrix(y_true_labels, y_pred_labels, labels=["embb", "urllc", "mmtc"])
    
    # --- 4. GENERATE GRAPHS ---
    print("[4] Generating graphs...")
    
    # Set a nice style for the graphs
    sns.set_theme(style="whitegrid")
    
    # Graph 1: Confusion Matrix Heatmap
    plt.figure(figsize=(8, 6))
    sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', 
                xticklabels=["eMBB", "uRLLC", "mMTC"], 
                yticklabels=["eMBB", "uRLLC", "mMTC"])
    plt.title(f"Validation Data Confusion Matrix\nAccuracy: {acc*100:.2f}%", fontsize=14, pad=15)
    plt.ylabel("Actual Label (Ground Truth)", fontsize=12)
    plt.xlabel("Predicted Label (Model Output)", fontsize=12)
    plt.tight_layout()
    plt.savefig("report_confusion_matrix.png", dpi=300)
    plt.show()
    
    # Graph 2: Feature Importance
    # This shows which packet characteristics the model relies on most
    plt.figure(figsize=(10, 6))
    importances = model.feature_importances_
    indices = np.argsort(importances)[::-1]
    
    sns.barplot(x=importances[indices], y=[FEATURE_COLS[i] for i in indices], palette="viridis")
    plt.title("XGBoost Feature Importance (Validation Data)", fontsize=14, pad=15)
    plt.xlabel("Relative Importance", fontsize=12)
    plt.ylabel("Feature", fontsize=12)
    plt.tight_layout()
    plt.savefig("report_feature_importance.png", dpi=300)
    plt.show()

if __name__ == "__main__":
    main()