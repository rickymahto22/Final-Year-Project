import os
import pandas as pd
import numpy as np
from flask import Flask, render_template, request, jsonify
from sklearn.preprocessing import MinMaxScaler
from tensorflow.keras.models import Sequential
from tensorflow.keras.layers import Dense, Input
from tensorflow.keras.models import Model

# --- NEW: Import Gemini ---
import google.generativeai as genai

from dotenv import load_dotenv
load_dotenv()

app = Flask(__name__)
UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# --- NEW: Configure Gemini API ---
# Replace 'YOUR_API_KEY' with your actual key, or set it as an environment variable
my_api_key = os.getenv("GEMINI_API_KEY")
if not my_api_key:
    print("❌ ERROR: GEMINI_API_KEY not found. Did you create the .env file?")
else:
    # Configure Gemini
    genai.configure(api_key=my_api_key)

# --- AUTOENCODER ENGINE (Keep your existing analyze_drift function EXACTLY as is) ---
def analyze_drift(filepath):
    # ... (Keep your existing code here. Do not remove it.) ...
    # (I am omitting the full function body to save space, but ensure you keep 
    # the version that returns "feature_importance" and "column_names")
    try:
        df = pd.read_csv(filepath)
        numeric_data = df.select_dtypes(include=[np.number])
        if numeric_data.empty:
            return {"error": "No numeric data found."}
        
        column_names = numeric_data.columns.tolist() 
        data = numeric_data.values
        scaler = MinMaxScaler()
        scaled_data = scaler.fit_transform(data)

        input_dim = scaled_data.shape[1]
        encoding_dim = max(2, input_dim // 2)
        input_layer = Input(shape=(input_dim,))
        encoder = Dense(encoding_dim, activation="relu")(input_layer)
        decoder = Dense(input_dim, activation="sigmoid")(encoder)
        autoencoder = Model(inputs=input_layer, outputs=decoder)
        autoencoder.compile(optimizer='adam', loss='mse')
        autoencoder.fit(scaled_data, scaled_data, epochs=50, batch_size=16, verbose=0)

        reconstructions = autoencoder.predict(scaled_data)
        mse = np.mean(np.power(scaled_data - reconstructions, 2), axis=1)
        feature_errors = np.abs(scaled_data - reconstructions)
        
        mean_error = float(np.mean(mse))
        std_dev = float(np.std(mse))
        threshold = mean_error + 2 * std_dev
        drift_indices = np.where(mse > threshold)[0].tolist()
        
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
        print(f"Error: {e}")
        return {"error": str(e)}

# --- ROUTES ---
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
        analysis_result = analyze_drift(filepath)
        return jsonify(analysis_result)

# --- NEW: Gemini Explanation Route ---
@app.route('/explain_drift', methods=['POST'])
def explain_drift():
    try:
        data = request.json
        trace_index = data.get('trace_index')
        error_val = data.get('error_val')
        threshold = data.get('threshold')
        top_features = data.get('top_features') # List of {label: "Activity A", value: 0.5}

        # prompt engineering
        prompt = f"""
        You are an expert Data Scientist specializing in Process Mining and Anomaly Detection.
        Analyze the following drift point detected in a medical/business process log:

        - Trace Index: {trace_index}
        - Reconstruction Error: {error_val} (Normal Threshold: {threshold})
        - Top Contributing Activities (Activities that deviated most):
        {top_features}

        Explain briefly in 3 bullet points:
        1. Severity: Is this a minor or major deviation?
        2. Root Cause: Which activity is the likely culprit and why?
        3. Recommendation: What should an analyst check?
        
        Keep it professional, concise, and direct.
        """

        model = genai.GenerativeModel('gemini-2.5-flash')
        response = model.generate_content(prompt)
        
        return jsonify({"explanation": response.text})

    except Exception as e:
        return jsonify({"explanation": f"Error generating insight: {str(e)}"})

if __name__ == '__main__':
    app.run(debug=True, port=5000)