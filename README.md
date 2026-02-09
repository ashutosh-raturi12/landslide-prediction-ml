# 🌍 Landslide Prediction System (Machine Learning)

A Machine Learning based web application that predicts landslide risk
using historical and environmental data.  
The system is built using Flask and a Random Forest model.

---

## 🚀 Features
- Predicts landslide risk based on environmental parameters
- Machine Learning model trained using Random Forest
- Web interface for user input and prediction
- Stores prediction history
- Clean and simple UI

---

## 🧠 Machine Learning Overview
- Algorithm: Random Forest Classifier
- Input Features: rainfall, elevation, slope, ndvi, soil
- Output: Landslide risk prediction (Yes / No)

---

## 🛠️ Tech Stack
- Python
- Flask
- Scikit-learn
- Pandas, NumPy
- HTML, CSS, JavaScript

---

## 📁 Project Structure

```
landslide-prediction-ml/
│── app.py
│── train_model.py
│── landslide_dataset.csv
│── requirements.txt
│── README.md
│
├── static/
│   ├── style.css
│   └── script.js
│
└── templates/
    ├── index.html
    ├── about.html
    ├── contact.html
    └── history.html
```

---
## ▶️ How to Run the Project

1. Create virtual environment

2. Activate environment

3. Install dependencies

4. Train the ML model

5. Run the Flask app

---

## ⚠️ Important Note
The trained model file (`model.pkl`) is not included in the repository.  
Run `train_model.py` before starting the application.

---

## 📌 Use Case
This project can help in early warning systems for landslide-prone areas
by analyzing environmental conditions using Machine Learning.
