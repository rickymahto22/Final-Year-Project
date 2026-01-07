import os
import pandas as pd
import numpy as np
from flask import Flask, render_template, request, jsonify
from sklearn.preprocessing import MinMaxScaler
from tensorflow.keras.models import Sequential, Model
from tensorflow.keras.layers import Dense, Input
import google.generativeai as genai

# --- 1. SETUP & CONFIGURATION ---
from dotenv import load_dotenv
load_dotenv()  # Load API Key from .env file

app = Flask(__name__)
UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Get Gemini Key (Securely)
my_api_key = os.getenv("GEMINI_API_KEY")

# FALLBACK: If .env fails, paste key here (ONLY FOR LOCAL TESTING)
if not my_api_key:
    # my_api_key = "PASTE_YOUR_KEY_HERE_IF_ENV_FAILS" 
    print("⚠️ WARNING: No API Key found in .env")

if my_api_key:
    genai.configure(api_key=my_api_key)


# --- 2. THE SMART ANALYZE FUNCTION (UPDATED) ---
def analyze_drift(filepath):
    print("--- 1. Starting Analysis ---")
    try:
        # ==========================================
        # 1. SMART FILE CONVERSION (XLSX -> CSV/DF)
        # ==========================================
        if filepath.endswith(('.xlsx', '.xls')):
            print("--- Detected Excel File. Converting to internal format... ---")
            # This reads the Excel and turns it into the same format as a CSV
            df = pd.read_excel(filepath, engine='openpyxl')
        else:
            # Standard CSV reading
            print("--- Detected CSV File. Reading... ---")
            try:
                df = pd.read_csv(filepath, encoding='utf-8')
            except UnicodeDecodeError:
                print("--- CSV Encoding Error. Retrying with Latin-1... ---")
                df = pd.read_csv(filepath, encoding='latin1')
        
        # Now 'df' is exactly the same, whether it came from Excel or CSV.
        print(f"--- Data Loaded Successfully: {len(df)} rows ---")

        # ==========================================
        # 2. SIZE LIMITER (For the large incident log)
        # ==========================================
        MAX_ROWS = 5000
        if len(df) > MAX_ROWS:
            print(f"--- Dataset too large ({len(df)} rows). Limiting to top {MAX_ROWS}. ---")
            df = df.head(MAX_ROWS)

        # ==========================================
        # 3. STANDARD PROCESSING (Rest of your code)
        # ==========================================
        numeric_data = df.select_dtypes(include=[np.number])
        if numeric_data.empty:
            print("--- ERROR: No numeric columns found ---")
            return {"error": "The dataset contains no numeric columns. Please upload a valid dataset."}
        
        column_names = numeric_data.columns.tolist() 
        data = numeric_data.values

        print("--- Scaling Data ---")
        scaler = MinMaxScaler()
        scaled_data = scaler.fit_transform(data)

        print("--- Building AI Model ---")
        input_dim = scaled_data.shape[1]
        encoding_dim = max(2, input_dim // 2)
        
        input_layer = Input(shape=(input_dim,))
        encoder = Dense(encoding_dim, activation="relu")(input_layer)
        decoder = Dense(input_dim, activation="sigmoid")(encoder)
        
        autoencoder = Model(inputs=input_layer, outputs=decoder)
        autoencoder.compile(optimizer='adam', loss='mse')
        
        print("--- Training AI (10 Epochs) ---")
        autoencoder.fit(scaled_data, scaled_data, epochs=10, batch_size=32, verbose=0)
        
        print("--- Calculating Drift ---")
        reconstructions = autoencoder.predict(scaled_data)
        mse = np.mean(np.power(scaled_data - reconstructions, 2), axis=1)
        feature_errors = np.abs(scaled_data - reconstructions)
        
        mean_error = float(np.mean(mse))
        std_dev = float(np.std(mse))
        threshold = mean_error + 2 * std_dev
        drift_indices = np.where(mse > threshold)[0].tolist()
        
        print(f"--- Analysis Complete. Found {len(drift_indices)} drift points. ---")
        
        results = {
            "total_traces": len(df),
            "drift_points_count": len(drift_indices),
            "reconstruction_errors": mse.tolist(),
            "drift_indices": drift_indices,
            "threshold": float(f"{threshold:.5f}"),
            "max_error": float(np.max(mse)),
            "mean_error": float(f"{mean_error:.6f}"),
            "std_dev": float(f"{std_dev:.6f}"),
            "mode": f"fixed({threshold:.4f})",
            "engine": "statistical",
            "column_names": column_names,
            "feature_importance": feature_errors.tolist() 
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
        print(f"File saved to: {filepath}")
        analysis_result = analyze_drift(filepath)
        return jsonify(analysis_result)

@app.route('/explain_drift', methods=['POST'])
def explain_drift():
    try:
        data = request.json
        trace_index = data.get('trace_index')
        error_val = data.get('error_val')
        threshold = data.get('threshold')
        top_features = data.get('top_features') 

        prompt = f"""
        You are an expert Data Scientist specializing in Anomaly Detection.
        Analyze this drift point:
        - Trace Index: {trace_index}
        - Reconstruction Error: {error_val} (Normal Threshold: {threshold})
        - Top Deviating Features:
        {top_features}

        Explain briefly in 3 bullet points:
        1. **Severity**: How bad is this deviation?
        2. **Root Cause**: Which feature is responsible?
        3. **Action**: What should be checked?
        """

        # Using the model available in your list
        model = genai.GenerativeModel('gemini-2.5-flash')
        response = model.generate_content(prompt)
        
        return jsonify({"explanation": response.text})

    except Exception as e:
        return jsonify({"explanation": f"Error generating insight: {str(e)}"})

if __name__ == '__main__':
    app.run(debug=True, port=5000)