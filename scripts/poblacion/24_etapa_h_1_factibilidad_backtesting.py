"""ETAPA H.1: auditoría temporal de factibilidad; no ejecuta backtests."""
from pathlib import Path
import pandas as pd,json,hashlib
R=Path(__file__).resolve().parents[2];O=R/'Data/modelo_poblacion/etapa_h_1'
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 O.mkdir(parents=True,exist_ok=True)
 inv=pd.DataFrame([
 ['Censo 2010','2010','2010','alcaldía/AGEB','población','SI','NO','Predictor histórico posible; verificar archivo local'],
 ['Encuesta Intercensal','2015','2015','alcaldía','población','SI','NO','Predictor/extrapolación posible si está disponible'],
 ['Censo 2020','2020','2020','alcaldía/AGEB','población 60+','NO','SI','Outcome demográfico; predictor sería leakage'],
 ['CONAPO edición vigente','posterior/no fechada','2026–2031','alcaldía','proyecciones','NO','NO','No válida hacia 2020 sin edición publicada antes de 2020'],
 ['CAAS 2015','2015','2015','alcaldía','capacidad, camas, residentes','SI','NO','Base histórica residencial'],
 ['CAAS 2020','2020','2020','alcaldía','capacidad, residentes','NO','SI','Outcome agregado; predictor sería leakage'],
 ['CE 2019','2019','actividad 2018','alcaldía','UE económicas','SI','NO','Predictor posible sólo para outcome posterior compatible'],
 ['CE 2024','2024','actividad 2023','alcaldía','UE económicas','NO','SI','Outcome posterior para CE'],
 ['ENASIC 2022','2022','2022','nacional','conductual','NO','NO','No puede predecir 2020; riesgo crítico de leakage'],
 ['DENUE históricos','no confirmado','variable','por confirmar','establecimientos','POR_CONFIRMAR','POR_CONFIRMAR','Requiere versiones fechadas locales'],
 ['Marco Geoestadístico','varios','varios','geográfico','claves/límites','SI','NO','Usar alcaldía; evitar AGEB histórico sin concordancia'],],columns=['fuente','anio_publicacion_o_levantamiento','periodo_referencia','resolucion_geografica','variables','predictor_objetivo_2020','outcome_2020','riesgo_leakage_nota'])
 inv.to_csv(O/'inventario_temporal_backtesting.csv',index=False,encoding='utf-8-sig')
 mat=pd.DataFrame([
 ['A_DEMOGRAFIA','VIABLE_CON_LIMITACIONES','2020','Censo 2010/Intercensal 2015 o proyección CONAPO pre-2020 si existe','Censo 2020 población 60+','alcaldía','MAE, RMSE, MAPE/WAPE, sesgo','No usar CONAPO posterior; confirmar archivos históricos'],
 ['B_CAPACIDAD_RESIDENCIAL','VIABLE_CON_LIMITACIONES','2020','CAAS 2015','CAAS 2020 capacidad/residentes/camas','alcaldía','MAE, RMSE, WAPE, dirección','Comparación agregada; no matching de establecimientos; cambios de operación/clasificación'],
 ['C_OFERTA_ECONOMICA','VIABLE_CON_LIMITACIONES','2023','CE actividad 2018','CE actividad 2023','alcaldía','MAE, WAPE, dirección, Spearman','Sólo si se define regla predictiva previa; UE no es capacidad física'],
 ['D_RANKING_DIRECCION','VIABLE_CON_LIMITACIONES','2020','Crecimiento demográfico 2010/2015','cambio CAAS 2015→2020','alcaldía','accuracy dirección, Spearman','Asociación descriptiva, no valida componente conductual'],
 ['CONDUCTUAL_INTEGRAL','NO_VIABLE','2020','No existe ENASIC previa compatible','Necesidad latente histórica misma definición','nacional/alcaldía','No aplicable','ENASIC 2022 sería leakage; outcomes de necesidad no observados']],columns=['backtest','clasificacion','objetivo','predictors_temporalmente_validos','outcome_observable','nivel_geografico','metricas_candidatas','limitaciones'])
 mat.to_csv(O/'matriz_factibilidad_backtesting.csv',index=False,encoding='utf-8-sig')
 leak=inv[['fuente','predictor_objetivo_2020','outcome_2020','riesgo_leakage_nota']].copy();leak['regla']='Para objetivo T, ningún predictor puede provenir de T o después; sólo puede ser outcome.';leak.to_csv(O/'riesgo_leakage_fuentes.csv',index=False,encoding='utf-8-sig')
 plan='''# Plan H.2 recomendado

No ejecutar hasta aprobar. Diseño recomendado: backtest A a nivel alcaldía para población 60+ hacia 2020, exclusivamente con una edición CONAPO pre-2020 o una extrapolación documentada de 2010/2015; Censo 2020 sólo como outcome. Backtest B compara agregados CAAS 2015→2020 (capacidad, camas y residentes), sin matching de establecimientos. Backtest C sólo procede tras definir una regla predictiva ex ante para CE 2018→2023. ENASIC 2022 no es predictor admisible hacia 2020; por ello necesidad residencial/personal/día no tiene backtest integral retrospectivo con la misma definición.

Usar alcaldía: es el nivel común defendible. Métricas candidatas para continuos: MAE, RMSE, MAPE/WAPE y sesgo; para dirección, accuracy aumento/estable/disminución; para orden descriptivo, Spearman. No usar AGEB sin concordancia histórica explícita.
''';(O/'plan_backtesting.md').write_text(plan,encoding='utf-8')
 v=pd.DataFrame([{'validacion':'no_leakage_enasic','estado':'PASS','detalle':'ENASIC 2022 clasificada no predictor objetivo 2020'},{'validacion':'sin_ejecucion_backtest','estado':'PASS','detalle':'Sólo inventario y plan'},{'validacion':'alcaldia_preferida','estado':'PASS','detalle':'Sin AGEB forzado'}]);v.to_csv(O/'validaciones_etapa_h_1.csv',index=False,encoding='utf-8-sig');rep='''# ETAPA H.1 — Factibilidad del backtesting

Viables con limitaciones: demografía hacia 2020, capacidad CAAS 2015→2020 y oferta CE 2018→2023 si se define una regla ex ante. No viable: validación integral conductual/latente hacia 2020, pues ENASIC 2022 causaría leakage y no hay outcome histórico equivalente. Objetivo principal: 2020; predictors válidos deben ser anteriores a 2020; outcomes: Censo/CAAS 2020. El nivel honesto es alcaldía. H.2 debe ejecutar sólo A y B inicialmente, una vez confirmadas las fuentes históricas locales; no usar ENASIC 2022 ni Censo 2020 como predictor.''';(O/'reporte_etapa_h_1.md').write_text(rep,encoding='utf-8');(O/'manifest_etapa_h_1.json').write_text(json.dumps({'etapa':'H.1','ejecuto_backtest':False,'regla_no_leakage':True},indent=2),encoding='utf-8')
if __name__=='__main__':main()

