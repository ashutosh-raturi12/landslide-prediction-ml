import pandas as pd
import joblib
import os
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, classification_report

csv_file = "landslide_dataset.csv"

if not os.path.exists(csv_file):
    print(f"❌ Error: '{csv_file}' not found. Please put the CSV file in this folder.")
    exit()

print(f"⏳ Loading dataset: {csv_file}...")
df = pd.read_csv(csv_file)

X = df[['rainfall', 'elevation', 'slope', 'ndvi', 'soil']]
y = df['landslide']

X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

print("⏳ Training Random Forest Model...")

model = RandomForestClassifier(n_estimators=200, max_depth=12, random_state=42)
model.fit(X_train, y_train)

preds = model.predict(X_test)
acc = accuracy_score(y_test, preds)


print(f"\n✅ Model Accuracy: {acc*100:.2f}%")
print("------------------------------------------------")
print("Classification Report:")
print(classification_report(y_test, preds))

joblib.dump(model, "model.pkl")
print("💾 'model.pkl' saved successfully.")
