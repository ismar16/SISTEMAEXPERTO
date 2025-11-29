# Ejemplo conceptual para mlservice/train.py
import pandas as pd
from prophet import Prophet
import joblib
import sqlite3

def entrenar_modelo_producto(producto_id):
    # 1. Conectar a tu DB real (sqlite o mysql)
    con = sqlite3.connect('../db.sqlite3')
    
    # 2. Extraer historial real de ventas de ese producto
    query = f"""
        SELECT fecha as ds, cantidad as y 
        FROM inventario_kardexmovimiento 
        WHERE producto_id = {producto_id} AND tipo = 'SALIDA_VENTA'
    """
    df = pd.read_sql_query(query, con)
    
    # 3. Entrenar el modelo (Aprender patrones)
    model = Prophet()
    model.fit(df)
    
    # 4. Guardar el "cerebro" entrenado en un archivo
    joblib.dump(model, f'modelos/producto_{producto_id}.pkl')
    print(f"Modelo para producto {producto_id} entrenado y guardado.")

if __name__ == "__main__":
    # Esto se correría cada noche o cada semana
    entrenar_modelo_producto(1)