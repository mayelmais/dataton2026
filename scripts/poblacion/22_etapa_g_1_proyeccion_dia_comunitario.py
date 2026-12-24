"""ETAPA G.1: proyección de necesidad latente día/comunitario."""
from pathlib import Path
import pandas as pd,numpy as np,hashlib,json
R=Path(__file__).resolve().parents[2];O=R/'Data/modelo_poblacion/etapa_g_1'; A=R/'Data/modelo_poblacion/etapa_a_1/proyeccion_demografica_edad_alcaldia.csv';B=R/'Data/modelo_poblacion/etapa_b/prevalencia_necesidad_funcional_2020.csv';C=R/'Data/modelo_poblacion/etapa_c_3/probabilidades_modeladas_edad_common6.csv';G=R/'Data/modelo_poblacion/etapa_g_0/probabilidades_transportables_dia_comunitario.csv';Y=[2026,2027,2029,2031]
def h(x):return hashlib.sha256(x.read_bytes()).hexdigest()
def main():
 O.mkdir(parents=True,exist_ok=True);ins=[A,B,C,G];before={str(x.relative_to(R)):h(x)for x in ins};p=pd.read_csv(A,dtype={'cvegeo_mun':'string'});p=p[p.anio_objetivo.isin(Y)];b=pd.read_csv(B,dtype={'cvegeo_mun':'string'})[['cvegeo_mun','grupo_edad','q_severe']];c=pd.read_csv(C);c=c[c.modelo.eq('M1')][['grupo_edad','need_severe_common6','pred_prob_needs_more_care']];c.need_severe_common6=c.need_severe_common6.astype(int);g=pd.read_csv(G)[['need_severe_common6','prob_dia','ic95_inf','ic95_sup']];g.need_severe_common6=g.need_severe_common6.astype(int)
 x=p.merge(b,on=['cvegeo_mun','grupo_edad'],validate='many_to_one');x['n_need']=x.pob_total*x.q_severe;x['n_noneed']=x.pob_total*(1-x.q_severe);d=pd.concat([x.assign(need_severe_common6=0),x.assign(need_severe_common6=1)]).merge(c,on=['grupo_edad','need_severe_common6'],validate='many_to_one').merge(g,on='need_severe_common6',validate='many_to_one');
 if d[['pob_total','q_severe','pred_prob_needs_more_care','prob_dia','ic95_inf','ic95_sup']].isna().any().any():raise ValueError('NA input')
 d['u_need']=np.where(d.need_severe_common6.eq(1),d.n_need*d.pred_prob_needs_more_care,0);d['u_noneed']=np.where(d.need_severe_common6.eq(0),d.n_noneed*d.pred_prob_needs_more_care,0);d['u_total']=d.u_need+d.u_noneed;d['dia_need']=d.u_need*d.prob_dia;d['dia_noneed']=d.u_noneed*d.prob_dia;d['necesidad_dia_comunitario']=d.dia_need+d.dia_noneed
 age=d.groupby(['cvegeo_mun','nom_mun','anio_base','anio_objetivo','horizonte_anios','grupo_edad','edad_min','edad_max','pob_total','q_severe','n_need','n_noneed'],as_index=False,dropna=False).agg(personas_unmet_care=('u_total','sum'),dia_need=('dia_need','sum'),dia_noneed=('dia_noneed','sum'),necesidad_dia_comunitario=('necesidad_dia_comunitario','sum'));age.to_csv(O/'necesidad_dia_comunitario_edad.csv',index=False,encoding='utf-8-sig')
 def ag(z,col):
  q=z.copy();q['r']=q.u_need*q[col]+q.u_noneed*q[col];q['pc']=np.where(q.need_severe_common6.eq(1),q.n_need,q.n_noneed);q['nc']=np.where(q.need_severe_common6.eq(1),q.n_need,0);return q.groupby(['cvegeo_mun','nom_mun','anio_objetivo'],as_index=False).agg(pob_60plus=('pc','sum'),personas_need=('nc','sum'),personas_unmet_care=('u_total','sum'),necesidad_dia_comunitario=('r','sum'))
 cen=ag(d,'prob_dia');base=cen[cen.anio_objetivo.eq(2026)][['cvegeo_mun','necesidad_dia_comunitario']].rename(columns={'necesidad_dia_comunitario':'r26'});cen=cen.merge(base,on='cvegeo_mun',validate='many_to_one');cen['share_dia_comunitario']=cen.necesidad_dia_comunitario/cen.pob_60plus;cen['cambio_abs_vs_2026']=cen.necesidad_dia_comunitario-cen.r26;cen['cambio_pct_vs_2026']=cen.cambio_abs_vs_2026/cen.r26;cen.loc[cen.anio_objetivo.eq(2026),['cambio_abs_vs_2026','cambio_pct_vs_2026']]=0;cen.drop(columns='r26').to_csv(O/'necesidad_dia_comunitario_alcaldia.csv',index=False,encoding='utf-8-sig')
 de=d.groupby(['cvegeo_mun','nom_mun','anio_objetivo','need_severe_common6'],as_index=False).agg(necesidad_dia_comunitario=('necesidad_dia_comunitario','sum'));de['share']=de.necesidad_dia_comunitario/de.groupby(['cvegeo_mun','anio_objetivo']).necesidad_dia_comunitario.transform('sum');de.to_csv(O/'descomposicion_dia_common6.csv',index=False,encoding='utf-8-sig')
 ss=[]
 for lab,col in [('LOW','ic95_inf'),('CENTRAL','prob_dia'),('HIGH','ic95_sup')]:q=ag(d,col);q['escenario_sensibilidad_parcial']=lab;ss.append(q)
 s=pd.concat(ss);s['tipo_incertidumbre']='ESCENARIO_DE_SENSIBILIDAD_PARCIAL_TASAS_G0';s['no_es_ic95_final_combinado']=True;s.to_csv(O/'sensibilidad_dia_comunitario.csv',index=False,encoding='utf-8-sig');after={str(x.relative_to(R)):h(x)for x in ins};v=pd.DataFrame([{'validacion':'16x4','estado':'PASS'if len(cen)==64 else'FAIL','detalle':str(len(cen))},{'validacion':'6edades','estado':'PASS'if len(age)==384 else'FAIL','detalle':str(len(age))},{'validacion':'bounds','estado':'PASS'if (d.necesidad_dia_comunitario<=d.u_total+1e-10).all()and(d.u_total<=(d.n_need+d.n_noneed)+1e-10).all()else'FAIL','detalle':'dia<=U<=pob'},{'validacion':'sensibilidad','estado':'PASS'if (s.pivot(index=['cvegeo_mun','anio_objetivo'],columns='escenario_sensibilidad_parcial',values='necesidad_dia_comunitario').eval('LOW<=CENTRAL and CENTRAL<=HIGH')).all()else'FAIL','detalle':'LOW CENTRAL HIGH'},{'validacion':'hashes','estado':'PASS'if before==after else'FAIL','detalle':'intactos'}]);v.to_csv(O/'validaciones_etapa_g_1.csv',index=False,encoding='utf-8-sig');
 if not v.estado.eq('PASS').all():raise RuntimeError('validacion')
 city=cen.groupby('anio_objetivo',as_index=False).agg(pob_60plus=('pob_60plus','sum'),necesidad_dia_comunitario=('necesidad_dia_comunitario','sum'));city['share']=city.necesidad_dia_comunitario/city.pob_60plus;cs=s.groupby(['anio_objetivo','escenario_sensibilidad_parcial'],as_index=False).necesidad_dia_comunitario.sum();rep=f'''# ETAPA G.1 — Necesidad latente día/comunitario

El indicador armoniza P4.14_7 y P4.55_3: expresa necesidad latente de una modalidad diurna/comunitaria, no demanda observada de centros de día, usuarios, plazas ni demanda efectiva.

## CDMX
```text
{city.to_csv(index=False,float_format='%.4f')}```
Referencia nacional C.2.1: 1.563%; no se forzó igualdad. LOW/CENTRAL/HIGH es sensibilidad parcial de tasas G.0, no IC95 combinado.
```text
{cs.to_csv(index=False,float_format='%.4f')}```
No se usaron CAAS, CE, DENUE ni oferta. Todas las {len(v)} validaciones PASS; hashes intactos.
''';(O/'reporte_etapa_g_1.md').write_text(rep,encoding='utf-8');(O/'manifest_etapa_g_1.json').write_text(json.dumps({'etapa':'G.1','estrategia':'TASAS_DIRECTAS_POR_COMMON6','inputs':before},ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()

