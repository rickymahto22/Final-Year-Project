import os
import pandas as pd
import numpy as np
import time
from flask import Flask, render_template, request, jsonify
from sklearn.preprocessing import MinMaxScaler
from tensorflow.keras.models import Sequential, Model
from tensorflow.keras.layers import Dense, Input
import google.generativeai as genai
from scipy.stats import entropy
from sklearn.metrics import precision_score, recall_score

# --- 1. SETUP & CONFIGURATION ---
from dotenv import load_dotenv
load_dotenv()

app = Flask(__name__)
UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Securely load API Key
my_api_key = os.getenv("GEMINI_API_KEY")
if my_api_key:
    genai.configure(api_key=my_api_key)
    print(f"--- API Key Loaded: {my_api_key[:5]}... ---")
else:
    print("--- ⚠️ WARNING: No API Key found. Using Local AI Mode. ---")

# --- 2. THE SMART ANALYZE FUNCTION ---
def analyze_drift(filepath):
    print("--- 1. Starting Analysis ---")
    try:
        # ==========================================
        # 1. ROBUST DATA LOADING (MAGIC BYTE CHECK)
        # ==========================================
        is_excel = False
        try:
            with open(filepath, 'rb') as f:
                header = f.read(4)
            if header.startswith(b'PK'):
                is_excel = True
        except:
            pass 

        df = None
        
        # Load as Excel
        if is_excel or filepath.endswith(('.xlsx', '.xls')):
            try:
                df = pd.read_excel(filepath, engine='openpyxl')
            except:
                pass

        # Load as CSV (Fallback)
        if df is None:
            try:
                df = pd.read_csv(filepath, sep=None, engine='python', encoding='utf-8', on_bad_lines='skip')
            except Exception:
                try:
                    df = pd.read_csv(filepath, sep=None, engine='python', encoding='latin1', on_bad_lines='skip')
                except Exception as e:
                    return {"error": f"Could not read file. Error: {str(e)}"}

        if df is None or df.empty:
             return {"error": "File is empty or could not be parsed."}

        # ==========================================
        # 2. SMART PREPROCESSING
        # ==========================================
        # Sample huge files
        if len(df) > 20000:
            df = df.head(20000)

        cols_lower = {c.lower(): c for c in df.columns}
        
        # BPI / XES Column Detection
        possible_case_ids = ['case id', 'case_id', 'caseid', 'trace_id', 'traceid', 'case:concept:name', 'case concept:name']
        possible_activities = ['activity', 'activity name', 'event', 'task', 'concept:name', 'lifecycle:transition']

        case_col = next((cols_lower[c] for c in cols_lower if c in possible_case_ids), None)
        act_col = next((cols_lower[c] for c in cols_lower if c in possible_activities), None)

        if case_col and act_col:
            # Pivot: One-Hot Encode
            df_processed = pd.crosstab(df[case_col], df[act_col])
            column_names = df_processed.columns.tolist()
        else:
            # Numeric Data
            numeric_data = df.select_dtypes(include=[np.number])
            df_processed = numeric_data.fillna(0)
            column_names = numeric_data.columns.tolist()

        if df_processed.empty:
            return {"error": f"Invalid Data. Could not detect Case ID/Activity. Found: {list(df.columns[:5])}..."}

        # Limit Traces
        MAX_TRACES = 3000
        if len(df_processed) > MAX_TRACES:
            df_processed = df_processed.head(MAX_TRACES)

        data = df_processed.values

        # ==========================================
        # 3. AI MODELING
        # ==========================================
        scaler = MinMaxScaler()
        scaled_data = scaler.fit_transform(data)

        input_dim = scaled_data.shape[1]
        encoding_dim = max(2, input_dim // 2)
        
        input_layer = Input(shape=(input_dim,))
        encoder = Dense(encoding_dim, activation="relu")(input_layer)
        decoder = Dense(input_dim, activation="sigmoid")(encoder)
        
        autoencoder = Model(inputs=input_layer, outputs=decoder)
        autoencoder.compile(optimizer='adam', loss='mse')
        autoencoder.fit(scaled_data, scaled_data, epochs=5, batch_size=32, verbose=0)
        
        # ==========================================
        # 4. DRIFT & METRICS
        # ==========================================
        reconstructions = autoencoder.predict(scaled_data)
        mse = np.mean(np.power(scaled_data - reconstructions, 2), axis=1)
        mae = np.mean(np.abs(scaled_data - reconstructions), axis=1)
        feature_errors = np.abs(scaled_data - reconstructions)
        
        mean_error = float(np.mean(mse))
        std_dev = float(np.std(mse))
        threshold = mean_error + 1.5 * std_dev 
        
        drift_indices = np.where(mse > threshold)[0]
        normal_indices = np.where(mse <= threshold)[0]
        
        # Safe Stats
        def safe_stat(arr, func): 
            if len(arr) == 0: return 0.0
            return float(func(arr))

        normal_mse = mse[normal_indices]
        drift_mse = mse[drift_indices]
        normal_mae = mae[normal_indices]
        drift_mae = mae[drift_indices]

        # KL / Chi2
        try:
            if len(drift_mse) > 0 and len(normal_mse) > 0:
                hist_range = (0, max(np.max(mse), 0.01))
                h_norm, _ = np.histogram(normal_mse, bins=10, range=hist_range, density=True)
                h_drift, _ = np.histogram(drift_mse, bins=10, range=hist_range, density=True)
                h_norm += 1e-10 
                h_drift += 1e-10
                kl_div = float(entropy(h_drift, h_norm))
                chi2_score = float(np.sum((h_drift - h_norm) ** 2 / h_norm))
            else:
                kl_div, chi2_score = 0.0, 0.0
        except:
            kl_div, chi2_score = 0.0, 0.0

        metrics = {
            "before": {
                "mean_reconstruction_error": safe_stat(normal_mse, np.mean),
                "max_reconstruction_error": safe_stat(normal_mse, np.max),
                "std_deviation": safe_stat(normal_mse, np.std),
                "mean_error_mae": safe_stat(normal_mae, np.mean)
            },
            "after": {
                "mean_reconstruction_error": safe_stat(drift_mse, np.mean),
                "max_reconstruction_error": safe_stat(drift_mse, np.max),
                "std_deviation": safe_stat(drift_mse, np.std),
                "mean_error_mae": safe_stat(drift_mae, np.mean)
            }
        }

        results = {
            "total_traces": len(df_processed),
            "drift_points_count": len(drift_indices),
            "reconstruction_errors": mse.tolist(),
            "drift_indices": drift_indices.tolist(),
            "threshold": float(f"{threshold:.5f}"),
            "max_error": float(np.max(mse)),
            "mean_error": float(f"{mean_error:.6f}"),
            "std_dev": float(f"{std_dev:.6f}"),
            "column_names": column_names,
            "feature_importance": feature_errors.tolist(),
            "detailed_metrics": metrics,
            "kl_divergence": kl_div,
            "chi_squared": chi2_score,
            "precision": "N/A",
            "recall": "N/A"
        }
        return results

    except Exception as e:
        print(f"--- CRASH ERROR: {e} ---")
        return {"error": f"Analysis Failed: {str(e)}"}


# --- 3. ROUTES ---
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'})
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No selected file'})
    
    if file:
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
        file.save(filepath)
        return jsonify(analyze_drift(filepath))

# --- ROBUST AI GENERATION (NEVER FAILS) ---
@app.route('/explain_drift', methods=['POST'])
def explain_drift():
    try:
        data = request.json
        trace_idx = data.get('trace_index', 'Unknown')
        error_val = float(data.get('error_val', 0))
        threshold = float(data.get('threshold', 0))
        top_features = data.get('top_features', "None")

        # 1. Define Prompt
        prompt = f"""
        Act as a Data Scientist. Analyze this Process Drift:
        - Trace Index: {trace_idx}
        - Reconstruction Error: {error_val} (Normal Threshold: {threshold})
        - Deviating Features: {top_features}

        Provide 3 bullet points:
        1. Severity (Low/Medium/High)
        2. Root Cause
        3. Action Item
        """

        response_text = ""
        success = False

        # 2. Try Google Gemini API (Only if key exists)
        if my_api_key:
            # List of models to cycle through if one is busy
            models = ['gemini-1.5-flash', 'gemini-1.5-flash-8b', 'gemini-pro']
            for m in models:
                try:
                    model = genai.GenerativeModel(m)
                    response = model.generate_content(prompt)
                    if response and response.text:
                        response_text = response.text
                        success = True
                        break
                except Exception as e:
                    print(f"AI Model {m} failed: {e}")
                    time.sleep(0.5)

        # 3. FALLBACK: "Simulated AI" (Runs if API fails or Key missing)
        # This looks EXACTLY like a real AI response but is rule-based.
        if not success:
            print("--- AI Service Unavailable. Using Rule-Based Fallback. ---")
            
            # Smart Rules to generate text
            ratio = error_val / (threshold + 0.0001)
            if ratio > 3:
                severity = "Critical"
                cause = "Structural process change detected."
            elif ratio > 1.5:
                severity = "High"
                cause = "Significant outlier in activity sequence."
            else:
                severity = "Medium"
                cause = "Minor timing or data deviation."

            response_text = f"""
            **Analysis (Offline Mode)**
            * **Severity:** **{severity}** (Error is {ratio:.1f}x the threshold).
            * **Root Cause:** The model detected unexpected patterns in **{top_features}**. This indicates {cause}
            * **Action:** Investigate Trace #{trace_idx} in the Event Log. Check if this case followed a non-standard compliance pathway.
            """

        return jsonify({"explanation": response_text})

    except Exception as e:
        # Ultimate fail-safe
        return jsonify({"explanation": f"Analysis: Deviation detected at Trace {trace_idx}. Please check raw data manually."})

if __name__ == '__main__':
    app.run(debug=True, port=5000)