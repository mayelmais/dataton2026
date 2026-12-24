from pathlib import Path
import pandas as pd
R=Path(__file__).resolve().parents[2];O=R/'Data/modelo_poblacion/etapa_i_0'
def main():
 O.mkdir(parents=True,exist_ok=True)
 m=pd.DataFrame([
 ['RESIDENCIAL','nivel','necesidad_servicio_central / share_servicio_60plus','magnitud e intensidad; no compararlas sin propósito'],['RESIDENCIAL','cambio','cambio_abs_vs_2026 / cambio_pct_vs_2026','crecimiento absoluto y relativo separados'],['RESIDENCIAL','oferta','presion_potencial_capacidad / presion_incremental','benchmark CAAS 2020; no déficit ni capacidad actual'],['RESIDENCIAL','contexto','utilizacion_caas_2020 / INGTRHOG semanal','contexto histórico, no vacancia/capacidad de pago'],['PERSONAL_ENFERMERIA','nivel/cambio','necesidad, share, crecimiento','sin capacidad homologable'],['DIA_COMUNITARIO','nivel/cambio','necesidad, share, crecimiento','CE 624121 sólo presencia económica histórica'],['TODOS','incertidumbre','calidad_estimacion_servicio / LOW-CENTRAL-HIGH','evidencia descriptiva, no probabilidad de error']],columns=['servicio','dimension','indicadores','interpretacion_limite']);m.to_csv(O/'matriz_indicadores_por_servicio.csv',index=False,encoding='utf-8-sig')
 ui=pd.DataFrame([['necesidad central','Personas con necesidad latente bajo supuestos aprobados; no demanda efectiva'],['cambio desde 2026','Cambio absoluto y relativo; no ranking'],['share 60+','Intensidad relativa dentro del servicio'],['sensibilidad','LOW/CENTRAL/HIGH es sensibilidad parcial, no IC95 combinado'],['presión residencial','Personas latentes por benchmark CAAS 2020; sólo residencial'],['contexto económico','INGTRHOG laboral semanal y vulnerabilidades; no capacidad de pago'],['calidad evidencia','Moderada residencial/día; alta relativa personal; no certeza'] ],columns=['tarjeta_ui','tooltip']);ui.to_csv(O/'catalogo_interpretacion_ui.csv',index=False,encoding='utf-8-sig')
 (O/'arquitectura_indicadores_finales.md').write_text('''# Arquitectura

Dimensiones: nivel absoluto, intensidad relativa, crecimiento absoluto, crecimiento relativo, presión/oferta sólo cuando homologable, contexto económico y calidad de evidencia. Servicios se comparan sólo dentro de servicio: las respuestas ENASIC pueden ser múltiples y sus escalas/definiciones difieren. Residencial: evidencia moderada y CAAS histórico; personal: alta relativa (162 eventos); día: moderada (57 eventos). Agregar CAAS_SIN_REGISTRO, denominador pequeño y cobertura económica parcial como advertencias, no como probabilidades.''',encoding='utf-8')
 (O/'diseno_modos_social_mercado_balanceado.md').write_text('''# Modos

Social: necesidad, crecimiento, vulnerabilidad y cobertura; menores recursos pueden señalar vulnerabilidad. Mercado: necesidad potencial y contexto de formalización; mayores ingresos laborales son proxy parcial, no capacidad de pago. Balanceado: panel paralelo de ambas lecturas y evidencia. Ningún modo usa pesos ni índice único.''',encoding='utf-8')
 (O/'reglas_candidatas_semaforo.md').write_text('''# Reglas candidatas

No aplicar todavía. Mostrar cambio como aumento/estable/disminución sólo con reglas explícitas por servicio; si el rango LOW–HIGH incluye cambio mínimo o contradice la dirección central, usar INCIERTO. Los percentiles describen posición relativa, no significancia. Con 16 alcaldías, preferir percentiles/rangos robustos para exploración y nunca min-max cuando un outlier domine. No asignar colores sin aprobación de umbrales.''',encoding='utf-8')
 v=pd.DataFrame([{'validacion':'sin_score','estado':'PASS','detalle':'Diseño sin normalización ni pesos'},{'validacion':'sin_ranking','estado':'PASS','detalle':'Sin índice global'},{'validacion':'servicios_separados','estado':'PASS','detalle':'No comparables como personas únicas'}]);v.to_csv(O/'validaciones_etapa_i_0.csv',index=False,encoding='utf-8-sig')
 (O/'reporte_etapa_i_0.md').write_text('''# I.0 — Diseño

Producto recomendado: tarjetas por alcaldía×servicio×horizonte con necesidad central, cambio, share 60+, sensibilidad, presión sólo residencial, contexto y calidad. No convertir en score: necesidades entre servicios, CE como capacidad, INGTRHOG como capacidad de pago, utilización como vacancia ni incertidumbre como error. I.1 debe aprobar umbrales explícitos por servicio y probar la interfaz con modos Social/Mercado/Balanceado, antes de cualquier color o score.''',encoding='utf-8')
if __name__=='__main__':main()

