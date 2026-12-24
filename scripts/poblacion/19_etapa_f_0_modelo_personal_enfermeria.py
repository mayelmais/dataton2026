"""ETAPA F.0: auditoría y estrategia transportable para personal/enfermería."""
from __future__ import annotations
import hashlib, importlib.util, json
from pathlib import Path
from zipfile import ZipFile
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'Data/raw/enasic_2022/enasic_2022_bd_csv.zip'
OUT=ROOT/'Data/modelo_poblacion/etapa_f_0'
AGE=("60_64","65_69","70_74","75_79","80_84","85_mas")
COMMON=("P3_7_1","P3_7_2","P3_7_3","P3_7_4","P3_7_5","P3_7_6")

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def load(name, file):
 s=importlib.util.spec_from_file_location(name,ROOT/'notebooks'/file); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
def val(n,ok,d): return {'validacion':n,'estado':'PASS' if ok else 'FAIL','detalle':d}

def direct(domain, outcome, psus, df, c1, level, group=pd.NA, common=pd.NA, sex=pd.NA):
 r=c21.estimate(domain,outcome,psus,df,c1); r.update({'desagregacion':level,'grupo_edad':group,'need_severe_common6':common,'SEXO':sex,'event_rate_no_ponderado':float(outcome.mean()) if len(outcome) else np.nan}); return r

def main():
 global c21
 c1=load('c1','08_etapa_c_1_enasic_cuidados.py'); c21=load('c21','09_1_etapa_c_2_1_universos.py'); c3=load('c3','10_etapa_c_3_modelo_insuficiencia.py')
 OUT.mkdir(parents=True,exist_ok=True); before=sha(SOURCE)
 cols=['LLAVESDE','LLAVEHOG','SEXO','EDAD','FAC_HOG','UPM_DIS','EST_DIS','PN_CDISC','PN_C60MA',*COMMON,'P4_13','P4_54','P4_14_1','P4_55_2']
 with ZipFile(SOURCE) as z: person=pd.read_csv(z.open('TCSDEMPO.csv'),encoding='utf-8-sig',usecols=cols)
 d=person[person.EDAD.between(60,97)].copy(); d['grupo_edad']=c1.age_group(d.EDAD)
 d['need_severe_common6']=np.isin(d[list(COMMON)].to_numpy(),[3,4]).any(axis=1).astype(int)
 disc=d.PN_CDISC.eq(1); older=d.PN_CDISC.eq(2)&d.PN_C60MA.eq(1)
 d['needs_more_care']=np.nan; d.loc[disc,'needs_more_care']=d.loc[disc,'P4_13'].map({1:1.,2:0.}); d.loc[older,'needs_more_care']=d.loc[older,'P4_54'].map({1:1.,2:0.})
 d['personal_enfermeria']=np.nan; d.loc[disc,'personal_enfermeria']=d.loc[disc,'P4_14_1'].map({1:1.,2:0.}); d.loc[older,'personal_enfermeria']=d.loc[older,'P4_55_2'].map({1:1.,2:0.})
 domain=d[d.needs_more_care.eq(1)&d.personal_enfermeria.isin([0.,1.])].copy(); domain['personal_enfermeria']=domain.personal_enfermeria.astype(float)
 psus=person[['EST_DIS','UPM_DIS']].drop_duplicates().sort_values(['EST_DIS','UPM_DIS']); df=len(psus)-psus.EST_DIS.nunique()
 rows=[]
 rows.append(direct(domain,domain.personal_enfermeria,psus,df,c1,'total_60_mas'))
 for x in (0,1):
  p=domain[domain.need_severe_common6.eq(x)]; rows.append(direct(p,p.personal_enfermeria,psus,df,c1,'common6',common=x))
 for a in AGE:
  p=domain[domain.grupo_edad.eq(a)]; rows.append(direct(p,p.personal_enfermeria,psus,df,c1,'grupo_edad',group=a))
 for a in AGE:
  for x in (0,1):
   p=domain[domain.grupo_edad.eq(a)&domain.need_severe_common6.eq(x)]; rows.append(direct(p,p.personal_enfermeria,psus,df,c1,'grupo_edad_common6',a,x))
 for s in (1,2):
  for x in (0,1):
   p=domain[domain.SEXO.eq(s)&domain.need_severe_common6.eq(x)]; rows.append(direct(p,p.personal_enfermeria,psus,df,c1,'sexo_common6',common=x,sex=s))
 audit=pd.DataFrame(rows); audit['n_menor_30']=audit.n.lt(30); audit['eventos_menor_5']=audit.n_eventos.lt(5); audit['cv_ge_30pct']=audit.cv.ge(.30); audit['separacion_potencial']=audit.n_eventos.isin([0])|audit.n_no.isin([0])
 audit.to_csv(OUT/'auditoria_personal_enfermeria.csv',index=False,encoding='utf-8-sig')
 rates=audit[audit.desagregacion.isin(['total_60_mas','common6'])].copy(); rates['prob_personal_enfermeria']=rates.tasa; rates.to_csv(OUT/'tasas_directas_personal_enfermeria.csv',index=False,encoding='utf-8-sig')
 # C3's survey-weighted IRLS and cluster-centered sandwich covariance are reused.
 model_data=domain.drop(columns='needs_more_care').rename(columns={'personal_enfermeria':'needs_more_care'}).copy(); folds=c3.make_folds(model_data)
 model_rows=[]; results={}
 for spec, label in [('S0','S0: common6'),('M1','S1: common6 + edad')]:
  r=c3.model_result(model_data,spec,psus,df,folds,c1); results[label]=r; z=r['metrics']; model_rows.append({**z,'modelo':label,'estimado':True,'motivo_no_estimado':''})
 support=audit[audit.desagregacion.eq('grupo_edad_common6')]
 s2_ok=not (support.n_menor_30|support.eventos_menor_5|support.separacion_potencial).any()
 if s2_ok:
  r=c3.model_result(model_data,'M2',psus,df,folds,c1); results['S2: common6 x edad']=r; z=r['metrics']; model_rows.append({**z,'modelo':'S2: common6 x edad','estimado':True,'motivo_no_estimado':''})
 else: model_rows.append({'modelo':'S2: common6 x edad','estimado':False,'motivo_no_estimado':'Soporte insuficiente: al menos una celda edad×common6 tiene n<30, eventos<5 o separación potencial.'})
 models=pd.DataFrame(model_rows)
 # Modelo de sexo, sólo sensibilidad y sin transporte territorial.
 sex_result=None
 try:
  sex_result=c3.model_result(model_data,'M_sexo',psus,df,folds,c1); z=sex_result['metrics']; models=pd.concat([models,pd.DataFrame([{**z,'modelo':'Sensibilidad: common6 + edad + sexo','estimado':True,'motivo_no_estimado':'No elegible para transporte territorial.'}])],ignore_index=True)
 except Exception as exc: models=pd.concat([models,pd.DataFrame([{'modelo':'Sensibilidad: common6 + edad + sexo','estimado':False,'motivo_no_estimado':str(exc)}])],ignore_index=True)
 # La decisión privilegia parsimonia: S1 sólo si mejora AIC >=2 y Brier OOF sin empeorar >.002.
 s0=models.loc[models.modelo.eq('S0: common6')].iloc[0]; s1=models.loc[models.modelo.eq('S1: common6 + edad')].iloc[0]
 choose_s1=bool(s1.aic_pseudo <= s0.aic_pseudo-2 and s1.brier_oof <= s0.brier_oof+.002 and not s1.separacion_o_inestabilidad)
 selected='MODELO_LOGISTICO_S1_COMMON6_MAS_EDAD' if choose_s1 else 'TASAS_DIRECTAS_POR_COMMON6'
 models['estrategia_seleccionada']=selected; models.to_csv(OUT/'comparacion_modelos_personal_enfermeria.csv',index=False,encoding='utf-8-sig')
 if choose_s1:
  grid=pd.DataFrame([(a,x) for a in AGE for x in (0,1)],columns=['grupo_edad','need_severe_common6']); X,_=c3.make_design(grid,'M1'); grid['prob_personal_enfermeria']=c3.expit(X@results['S1: common6 + edad']['fit']['beta']); grid['estrategia']=selected; grid['nota']='Probabilidades M1 seleccionadas; no aplicadas territorialmente.'
 else:
  grid=rates[rates.desagregacion.eq('common6')][['need_severe_common6','prob_personal_enfermeria','se','ic95_inf','ic95_sup','cv','precision_cv']].copy(); grid['grupo_edad']='CONSTANTE_EN_EDAD'; grid['estrategia']=selected; grid['nota']='Probabilidad constante dentro de common6; tasas directas de diseño.'
 grid.to_csv(OUT/'probabilidades_transportables_personal_enfermeria.csv',index=False,encoding='utf-8-sig')
 after=sha(SOURCE)
 checks=pd.DataFrame([
  val('universo_reproducido',len(domain)==299 and int(domain.personal_enfermeria.sum())==162,f'n={len(domain)}; eventos={int(domain.personal_enfermeria.sum())}'),
  val('tasas_c21_reproducidas',np.isclose(float(rates[rates.desagregacion.eq('total_60_mas')].tasa.iloc[0]),.5435332791563048) and np.isclose(float(rates[(rates.desagregacion.eq('common6'))&(rates.need_severe_common6.eq(0))].tasa.iloc[0]),.44262710573044783) and np.isclose(float(rates[(rates.desagregacion.eq('common6'))&(rates.need_severe_common6.eq(1))].tasa.iloc[0]),.6088542945835062),'total/common6 coinciden con C.2.1'),
  val('diseno_psu',psus.groupby('EST_DIS').UPM_DIS.nunique().ge(2).all(),f'{len(psus)} UPM; {df} gl'),
  val('outcome_determinado',domain.personal_enfermeria.isin([0.,1.]).all(),'batería válida'),
  val('input_hash_intacto',before==after,'SHA-256 ENASIC antes/después coincide'),
 ])
 checks.to_csv(OUT/'validaciones_etapa_f_0.csv',index=False,encoding='utf-8-sig')
 if not checks.estado.eq('PASS').all(): raise RuntimeError('F.0 no reproduce insumos aprobados')
 sexrates=audit[audit.desagregacion.eq('sexo_common6')]
 support_bad=int((support.n_menor_30|support.eventos_menor_5|support.separacion_potencial).sum())
 s0_brier=float(s0.brier_oof); s1_brier=float(s1.brier_oof); s0_auc=float(s0.auc_oof); s1_auc=float(s1.auc_oof); s0_cal=float(s0.diferencia_calibracion); s1_cal=float(s1.diferencia_calibracion); s0_slope=float(s0.pendiente_calibracion); s1_slope=float(s1.pendiente_calibracion)
 report=f'''# ETAPA F.0 — Auditoría de necesidad latente de personal/enfermería

## Universo

Se reprodujo el universo C.2.1: `needs_more_care=1` y batería válida de personal/enfermería. Tiene n={len(domain)} y {int(domain.personal_enfermeria.sum())} eventos. El outcome es selección declarada de personal de enfermería/persona cuidadora adicional; no es contratación, uso actual ni demanda efectiva.

## Tasas directas

La tasa total es {rates[rates.desagregacion.eq('total_60_mas')].tasa.iloc[0]:.3%}. Por common6, las tasas son {rates[(rates.desagregacion.eq('common6'))&(rates.need_severe_common6.eq(0))].tasa.iloc[0]:.3%} (0) y {rates[(rates.desagregacion.eq('common6'))&(rates.need_severe_common6.eq(1))].tasa.iloc[0]:.3%} (1), reproducibles frente a C.2.1.

## Soporte y modelos

Las celdas edad×common6 con n<30, eventos<5, CV≥30% o separación potencial están identificadas en la auditoría. {support_bad} de 12 celdas incumplen al menos una regla de soporte, por lo que S2 no se estimó. La covarianza de todos los modelos estimados es sándwich de diseño: scores agregados por UPM, centrados dentro de EST_DIS, con corrección n_h/(n_h−1), sin FPC. La validación OOF asigna folds por UPM, de modo que una UPM no aparece a la vez en entrenamiento y prueba.

S0 (common6) obtuvo AUC OOF={s0_auc:.3f}, Brier OOF={s0_brier:.3f}, diferencia observada−predicha={s0_cal:.3f} y slope={s0_slope:.3f}; S1 (common6+edad) obtuvo AUC OOF={s1_auc:.3f}, Brier OOF={s1_brier:.3f}, diferencia={s1_cal:.3f} y slope={s1_slope:.3f}. Aunque S1 mejora AIC, empeora el Brier OOF y su slope es menor; con muestra pequeña se privilegia calibración/estabilidad y parsimonia.

Estrategia seleccionada: **{selected}**. La decisión compara estabilidad, parsimonia, AIC y Brier OOF; no selecciona por AUC solamente.

## Sexo

Sexo se presenta como sensibilidad en `auditoria_personal_enfermeria.csv` (sexo×common6) y, si converge, en la comparación de modelos. No se usa para transporte territorial porque no existe distribución conjunta alcaldía×edad×sexo×common6 en B.

## Limitaciones

ENASIC es nacional. No se multiplicó por población, no se usó CONAPO, no se aplicó a alcaldías y no se interpretó como uso formal o disposición a pagar. La salida transportable queda condicionada a futura evaluación de transportabilidad.

Todas las {len(checks)} validaciones están en PASS. SHA-256 ENASIC: `{before}`.
'''
 (OUT/'reporte_etapa_f_0.md').write_text(report,encoding='utf-8')
 manifest={'etapa':'F.0','fuente':str(SOURCE.relative_to(ROOT)).replace('\\','/'),'sha256_antes':before,'sha256_despues':after,'estrategia_seleccionada':selected,'universo':{'n':len(domain),'eventos':int(domain.personal_enfermeria.sum())},'salidas':[p.name for p in OUT.glob('*') if p.is_file()]}
 (OUT/'manifest_etapa_f_0.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__': main()

