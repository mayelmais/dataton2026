import pandas as pd
import os
import csv
from pathlib import Path

raiz_proyecto = Path.cwd()
if not (raiz_proyecto / "Data").exists():
    raiz_proyecto = raiz_proyecto.parent

ruta_raw = raiz_proyecto / "Data" / "raw" / "denue"
ruta_processed = raiz_proyecto / "Data" / "processed" / "denue"
ruta_processed.mkdir(parents=True, exist_ok=True)

archivos_denue = {
    2019: ruta_raw / "denue_2019" / "conjunto_de_datos" / "denue_cdmx_adultos_mayores_2019.csv",
    2022: ruta_raw / "denue_2022" / "conjunto_de_datos" / "denue_cdmx_adultos_mayores_2022.csv",
    2024: ruta_raw / "denue_2024" / "conjunto_de_datos" / "denue_cdmx_adultos_mayores_2024.csv",
    2026: ruta_raw / "denue_2026" / "conjunto_de_datos" / "denue_cdmx_adultos_mayores_2026.csv",
}

columnas_posibles = {
    'ID': ['ID', 'id'],
    'Codigo_SCIAN': ['Código de la clase de actividad', 'codigo_act'],
    'Cve_Ent': ['Clave entidad', 'cve_ent'],
    'Cve_Mun': ['Clave municipio', 'cve_mun'],
    'AGEB': ['Área geoestadística básica', 'Área geoestadística básica ', 'ageb'],
    'Latitud': ['Latitud', 'latitud'],
    'Longitud': ['Longitud', 'longitud'],
    'Tipo_Servicio': ['Nombre de clase de la actividad', 'nombre_act'],
    'Estrato_Personal': ['Descripcion estrato personal ocupado', 'per_ocu']
}

mapa_estrato = {
    '0 a 5 personas': 1, '0 a 5': 1, '6 a 10 personas': 2, '6 a 10': 2,
    '11 a 30 personas': 3, '11 a 30': 3, '31 a 50 personas': 4, '31 a 50': 4,
    '51 a 100 personas': 5, '51 a 100': 5, '101 a 250 personas': 6, '101 a 250': 6,
    '251 y más personas': 7, '251 y más': 7
}

correcciones_texto = {
    'Ã¡': 'á', 'Ã©': 'é', 'Ã­': 'í', 'Ã³': 'ó', 'Ãº': 'ú', 'Ã±': 'ñ',
    'Ã\x81': 'Á', 'Ã\x89': 'É', 'Ã\x8d': 'Í', 'Ã\x93': 'Ó', 'Ã\x9a': 'Ú', 'Ã\x91': 'Ñ'
}

print(f"Iniciando limpieza desde: {raiz_proyecto}\n")

for anio, ruta_completa in archivos_denue.items():
    try:
        try:
            df = pd.read_csv(ruta_completa, encoding='utf-8', dtype=str)
        except UnicodeDecodeError:
            df = pd.read_csv(ruta_completa, encoding='latin1', dtype=str)
            
        df.columns = df.columns.str.strip()
        
        cols_finales = {}
        for col_nueva, opciones in columnas_posibles.items():
            for opcion in opciones:
                if opcion in df.columns:
                    cols_finales[opcion] = col_nueva
                    break
        
        df = df[list(cols_finales.keys())].copy()
        df.rename(columns=cols_finales, inplace=True)
        
        df['Anio_Corte'] = anio
        
        if 'AGEB' in df.columns:
            df['AGEB'] = df['AGEB'].fillna('')
            df['AGEB'] = df['AGEB'].str.strip().str.rjust(5, ' ')

        if 'Tipo_Servicio' in df.columns:
            for mal, bien in correcciones_texto.items():
                df['Tipo_Servicio'] = df['Tipo_Servicio'].str.replace(mal, bien, regex=False)
            
            df['Es_Publico'] = df['Tipo_Servicio'].str.contains('público', case=False, na=False).astype(int)
            
        if 'Estrato_Personal' in df.columns:
            df['Tamanio_Numerico'] = df['Estrato_Personal'].map(mapa_estrato).fillna(0).astype(int)
        
        nombre_salida = f"denue_cdmx_adultos_mayores_{anio}_limpio.csv"
        ruta_salida = ruta_processed / nombre_salida
        
        df.to_csv(ruta_salida, index=False, encoding='utf-8-sig', quoting=csv.QUOTE_ALL)
        print(f"Listo: {nombre_salida} ({len(df)} registros)")
        
    except FileNotFoundError:
        print(f"No se encontró el archivo: {ruta_completa}")
    except Exception as e:
        print(f"Error al procesar {archivo}: {e}")

print("\nLimpieza completada.")
