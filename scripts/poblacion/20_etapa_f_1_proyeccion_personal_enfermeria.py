"""ETAPA F.1: proyección de necesidad latente de personal/enfermería."""
from __future__ import annotations
import hashlib,json
from pathlib import Path
import numpy as np
import pandas as pd
R=Path(__file__).resolve().parents[2]; O=R/'Data/modelo_poblacion/etapa_f_1'
P=R/'Data/modelo_poblacion/etapa_a_1/proyeccion_demografica_edad_alcaldia.csv'; B=R/'Data/modelo_poblacion/etapa_b/prevalencia_necesidad_funcional_2020.csv'; C=R/'Data/modelo_poblacion/etapa_c_3/probabilidades_modeladas_edad_common6.csv'; F=R/'Data/modelo_poblacion/etapa_f_0/probabilidades_transportables_personal_enfermeria.csv'
YEARS=[2026,2027,2029,2031]; REF=.04457184047089965
def h(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def v(n,x,d): return {'validacion':n,'estado':'PASS' if x else 'FAIL','detalle':d}
def main():
 O.mkdir(parents=True,exist_ok=True); ins=[P,B,C,F]; before={str(x.relative_to(R)):h(x) for x in ins}
 pop=pd.read_csv(P,dtype={'cvegeo_mun':'string'}); pop=pop[pop.anio_objetivo.isin(YEARS)].copy()
 b=pd.read_csv(B,dtype={'cvegeo_mun':'string'})[['cvegeo_mun','grupo_edad','q_severe','se_q_severe','cv_q_severe']]
 c=pd.read_csv(C); c=c[c.modelo.eq('M1')][['grupo_edad','need_severe_common6','pred_prob_needs_more_care']]; c.need_severe_common6=c.need_severe_common6.astype(int)
 f=pd.read_csv(F); f=f[['need_severe_common6','prob_personal_enfermeria','se','ic95_inf','ic95_sup','cv','precision_cv']]; f.need_severe_common6=f.need_severe_common6.astype(int)
 base=pop.merge(b,on=['cvegeo_mun','grupo_edad'],validate='many_to_one'); base['n_need']=base.pob_total*base.q_severe; base['n_noneed']=base.pob_total*(1-base.q_severe)
 d=pd.concat([base.assign(need_severe_common6=0),base.assign(need_severe_common6=1)],ignore_index=True).merge(c,on=['grupo_edad','need_severe_common6'],validate='many_to_one').merge(f,on='need_severe_common6',validate='many_to_one')
 if d[['pob_total','q_severe','pred_prob_needs_more_care','prob_personal_enfermeria','ic95_inf','ic95_sup']].isna().any().any(): raise ValueError('NA en insumos requeridos tras uniones aprobadas')
 d['u_need']=np.where(d.need_severe_common6.eq(1),d.n_need*d.pred_prob_needs_more_care,0.); d['u_noneed']=np.where(d.need_severe_common6.eq(0),d.n_noneed*d.pred_prob_needs_more_care,0.); d['u_total']=d.u_need+d.u_noneed
 d['personal_need']=d.u_need*d.prob_personal_enfermeria; d['personal_noneed']=d.u_noneed*d.prob_personal_enfermeria; d['necesidad_personal_enfermeria']=d.personal_need+d.personal_noneed; d['estimate_central']=d.necesidad_personal_enfermeria
 age=(d.groupby(['cvegeo_mun','nom_mun','anio_base','anio_objetivo','horizonte_anios','grupo_edad','edad_min','edad_max','pob_total','q_severe','se_q_severe','cv_q_severe','n_need','n_noneed'],as_index=False,dropna=False).agg(u_need=('u_need','sum'),u_noneed=('u_noneed','sum'),personas_unmet_care=('u_total','sum'),personal_need=('personal_need','sum'),personal_noneed=('personal_noneed','sum'),necesidad_personal_enfermeria=('necesidad_personal_enfermeria','sum')))
 age['estimate_central']=age.necesidad_personal_enfermeria; age.to_csv(O/'necesidad_personal_enfermeria_edad.csv',index=False,encoding='utf-8-sig')
 def agg(x,prob):
  z=x.copy(); z['pn']=z.u_need*z[prob]; z['pnn']=z.u_noneed*z[prob]; z['r']=z.pn+z.pnn; z['needcomp']=np.where(z.need_severe_common6.eq(1),z.n_need,0.); z['popcomp']=np.where(z.need_severe_common6.eq(1),z.n_need,z.n_noneed)
  q=z.groupby(['cvegeo_mun','nom_mun','anio_objetivo'],as_index=False).agg(pob_60plus=('popcomp','sum'),personas_need=('needcomp','sum'),personas_unmet_care=('u_total','sum'),necesidad_personal_enfermeria=('r','sum'),personal_need=('pn','sum'),personal_noneed=('pnn','sum'))
  q['share_personal_enfermeria']=q.necesidad_personal_enfermeria/q.pob_60plus; return q
 central=agg(d,'prob_personal_enfermeria'); base2026=central[central.anio_objetivo.eq(2026)][['cvegeo_mun','necesidad_personal_enfermeria']].rename(columns={'necesidad_personal_enfermeria':'r26'}); central=central.merge(base2026,on='cvegeo_mun',validate='many_to_one'); central['cambio_abs_vs_2026']=central.necesidad_personal_enfermeria-central.r26; central['cambio_pct_vs_2026']=central.cambio_abs_vs_2026/central.r26; central.loc[central.anio_objetivo.eq(2026),['cambio_abs_vs_2026','cambio_pct_vs_2026']]=0.; central['estimate_central']=central.necesidad_personal_enfermeria; central=central.drop(columns='r26'); central.to_csv(O/'necesidad_personal_enfermeria_alcaldia.csv',index=False,encoding='utf-8-sig')
 decomp=d.groupby(['cvegeo_mun','nom_mun','anio_objetivo','need_severe_common6'],as_index=False).agg(personas_unmet_care=('u_total','sum'),necesidad_personal_enfermeria=('necesidad_personal_enfermeria','sum'),personal_need=('personal_need','sum'),personal_noneed=('personal_noneed','sum')); decomp['share_alcaldia_anio']=decomp.necesidad_personal_enfermeria/decomp.groupby(['cvegeo_mun','anio_objetivo']).necesidad_personal_enfermeria.transform('sum'); decomp.to_csv(O/'descomposicion_personal_common6.csv',index=False,encoding='utf-8-sig')
 ss=[]
 for lab,col in [('LOW','ic95_inf'),('CENTRAL','prob_personal_enfermeria'),('HIGH','ic95_sup')]:
  x=agg(d,col); x['escenario_sensibilidad_parcial']=lab; ss.append(x)
 sens=pd.concat(ss,ignore_index=True); bsen=sens[sens.anio_objetivo.eq(2026)][['cvegeo_mun','escenario_sensibilidad_parcial','necesidad_personal_enfermeria']].rename(columns={'necesidad_personal_enfermeria':'r26'}); sens=sens.merge(bsen,on=['cvegeo_mun','escenario_sensibilidad_parcial'],validate='many_to_one'); sens['cambio_abs_vs_2026']=sens.necesidad_personal_enfermeria-sens.r26; sens['cambio_pct_vs_2026']=sens.cambio_abs_vs_2026/sens.r26; sens.loc[sens.anio_objetivo.eq(2026),['cambio_abs_vs_2026','cambio_pct_vs_2026']]=0.; sens['tipo_incertidumbre']='ESCENARIO_DE_SENSIBILIDAD_PARCIAL_TASAS_F0'; sens['no_es_ic95_final_combinado']=True; sens.drop(columns='r26').to_csv(O/'sensibilidad_personal_enfermeria.csv',index=False,encoding='utf-8-sig')
 city=central.groupby('anio_objetivo',as_index=False).agg(pob_60plus=('pob_60plus','sum'),necesidad_personal_enfermeria=('necesidad_personal_enfermeria','sum')); city['share']=city.necesidad_personal_enfermeria/city.pob_60plus; city['cambio_abs']=city.necesidad_personal_enfermeria-city.loc[city.anio_objetivo.eq(2026),'necesidad_personal_enfermeria'].iloc[0]; city['cambio_pct']=city.cambio_abs/city.loc[city.anio_objetivo.eq(2026),'necesidad_personal_enfermeria'].iloc[0]; city.loc[city.anio_objetivo.eq(2026),['cambio_abs','cambio_pct']]=0.
 common=decomp.groupby(['anio_objetivo','need_severe_common6'],as_index=False).necesidad_personal_enfermeria.sum(); common['share']=common.necesidad_personal_enfermeria/common.groupby('anio_objetivo').necesidad_personal_enfermeria.transform('sum')
 after={str(x.relative_to(R)):h(x) for x in ins}; checks=pd.DataFrame([v('16x4',len(central)==64 and central.cvegeo_mun.nunique()==16,'64 filas'),v('6_edades',len(age)==384,'384 filas'),v('personal_le_unmet',(d.necesidad_personal_enfermeria<=d.u_total+1e-10).all(),'por celda'),v('unmet_le_poblacion',(d.u_total<=(d.n_need+d.n_noneed)+1e-10).all(),'por celda'),v('sumas',np.allclose(central.necesidad_personal_enfermeria,d.groupby(['cvegeo_mun','anio_objetivo']).necesidad_personal_enfermeria.sum().reindex(pd.MultiIndex.from_frame(central[['cvegeo_mun','anio_objetivo']]))),'edad/common6=alcaldía'),v('low_central_high',((sens.pivot(index=['cvegeo_mun','anio_objetivo'],columns='escenario_sensibilidad_parcial',values='necesidad_personal_enfermeria').eval('LOW <= CENTRAL and CENTRAL <= HIGH')).all()),'ordenado'),v('baseline_cero',np.isclose(central[central.anio_objetivo.eq(2026)].cambio_abs_vs_2026,0).all(),'2026'),v('sin_na',not central.isna().any().any() and not age.drop(columns='edad_max').isna().any().any(),'85+ edad_max es abierto'),v('hashes',before==after,'inputs intactos')]); checks.to_csv(O/'validaciones_etapa_f_1.csv',index=False,encoding='utf-8-sig');
 if not checks.estado.eq('PASS').all(): raise RuntimeError('validaciones F.1')
 citysens=sens.groupby(['anio_objetivo','escenario_sensibilidad_parcial'],as_index=False).necesidad_personal_enfermeria.sum(); agecity=age.groupby(['anio_objetivo','grupo_edad'],as_index=False).necesidad_personal_enfermeria.sum(); agegrowth=agecity[agecity.anio_objetivo.eq(2031)][['grupo_edad','necesidad_personal_enfermeria']].merge(agecity[agecity.anio_objetivo.eq(2026)][['grupo_edad','necesidad_personal_enfermeria']],on='grupo_edad',suffixes=('_2031','_2026')); agegrowth['cambio_abs_2026_2031']=agegrowth.necesidad_personal_enfermeria_2031-agegrowth.necesidad_personal_enfermeria_2026; agegrowth=agegrowth.sort_values('cambio_abs_2026_2031',ascending=False); report=f'''# ETAPA F.1 — Necesidad latente de personal/enfermería

La estimación representa personas de 60+ que presentan necesidad esperada de más cuidados y seleccionarían personal de enfermería/persona cuidadora como apoyo adicional. No son trabajadores, contratos, horas, uso observado, disposición a pagar ni demanda efectiva.

## CDMX

```text
{city.to_csv(index=False,float_format='%.4f')}```

La referencia nacional incondicional C.2.1 es {REF:.3%}; las diferencias no se fuerzan y reflejan estructura etaria, prevalencia funcional CDMX, modelo de insuficiencia y tasas por common6.

## Contribución common6

```text
{common.to_csv(index=False,float_format='%.4f')}```

## Sensibilidad parcial

```text
{citysens.to_csv(index=False,float_format='%.4f')}```

LOW/CENTRAL/HIGH usa sólo límites de tasas F.0 por common6. No es IC95 final combinado. Las tablas contienen los 64 resultados por alcaldía/año, 384 por edad y contribuciones de edad disponibles en la tabla detallada.

## Crecimiento por edad 2026–2031

```text
{agegrowth.to_csv(index=False,float_format='%.4f')}```

## Supuestos y límites

q_severe se mantiene constante por alcaldía×edad; C.3/M1 y tasas directas F.0 se reutilizan sin reestimación y sin variación de F.0 por edad. No se usaron CAAS, CE, DENUE o capacidad económica; no hay brecha, semáforo ni conversión persona=trabajador.

Todas las {len(checks)} validaciones están en PASS. Hashes de los cuatro inputs intactos.
'''; (O/'reporte_etapa_f_1.md').write_text(report,encoding='utf-8')
 man={'etapa':'F.1','estrategia_f0_fija':'TASAS_DIRECTAS_POR_COMMON6','inputs':{k:{'antes':before[k],'despues':after[k]} for k in before},'restricciones':['No proyección de oferta ni demanda efectiva','No trabajadores/FTE','No CAAS/CE/DENUE'],'salidas':[x.name for x in O.glob('*') if x.is_file()]}; (O/'manifest_etapa_f_1.json').write_text(json.dumps(man,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__': main()

