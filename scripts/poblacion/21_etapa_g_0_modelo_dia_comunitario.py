"""ETAPA G.0: auditoría conservadora de necesidad latente día/comunitario."""
from __future__ import annotations
import hashlib,importlib.util,json
from pathlib import Path
from zipfile import ZipFile
import numpy as np,pandas as pd
R=Path(__file__).resolve().parents[2]; Z=R/'Data/raw/enasic_2022/enasic_2022_bd_csv.zip'; O=R/'Data/modelo_poblacion/etapa_g_0'; AGE=('60_64','65_69','70_74','75_79','80_84','85_mas'); COM=('P3_7_1','P3_7_2','P3_7_3','P3_7_4','P3_7_5','P3_7_6')
def sh(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def ld(n,f): s=importlib.util.spec_from_file_location(n,R/'notebooks'/f);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def ck(n,x,d):return {'validacion':n,'estado':'PASS'if x else'FAIL','detalle':d}
def main():
 global c21
 c1=ld('c1','08_etapa_c_1_enasic_cuidados.py');c21=ld('c21','09_1_etapa_c_2_1_universos.py');c3=ld('c3','10_etapa_c_3_modelo_insuficiencia.py');O.mkdir(parents=True,exist_ok=True);before=sh(Z)
 cols=['SEXO','EDAD','FAC_HOG','UPM_DIS','EST_DIS','PN_CDISC','PN_C60MA',*COM,'P4_13','P4_54','P4_14_7','P4_55_3']
 with ZipFile(Z)as z:p=pd.read_csv(z.open('TCSDEMPO.csv'),encoding='utf-8-sig',usecols=cols)
 d=p[p.EDAD.between(60,97)].copy();d['grupo_edad']=c1.age_group(d.EDAD);d['need_severe_common6']=np.isin(d[list(COM)].to_numpy(),[3,4]).any(1).astype(int);a=d.PN_CDISC.eq(1);b=d.PN_CDISC.eq(2)&d.PN_C60MA.eq(1);d['needs_more_care']=np.nan;d.loc[a,'needs_more_care']=d.loc[a,'P4_13'].map({1:1.,2:0.});d.loc[b,'needs_more_care']=d.loc[b,'P4_54'].map({1:1.,2:0.});d['dia_comunitario']=np.nan;d.loc[a,'dia_comunitario']=d.loc[a,'P4_14_7'].map({1:1.,2:0.});d.loc[b,'dia_comunitario']=d.loc[b,'P4_55_3'].map({1:1.,2:0.});u=d[d.needs_more_care.eq(1)&d.dia_comunitario.isin([0.,1.])].copy();u['dia_comunitario']=u.dia_comunitario.astype(float);ps=p[['EST_DIS','UPM_DIS']].drop_duplicates();df=len(ps)-ps.EST_DIS.nunique()
 def est(x,l,g=pd.NA,c=pd.NA,s=pd.NA):
  r=c21.estimate(x,x.dia_comunitario,ps,df,c1);r.update({'desagregacion':l,'grupo_edad':g,'need_severe_common6':c,'SEXO':s,'tasa_no_ponderada':float(x.dia_comunitario.mean())if len(x)else np.nan});return r
 rows=[est(u,'total_60_mas')]+[est(u[u.need_severe_common6.eq(x)],'common6',c=x)for x in(0,1)]+[est(u[u.grupo_edad.eq(g)],'grupo_edad',g=g)for g in AGE]
 rows +=[est(u[u.grupo_edad.eq(g)&u.need_severe_common6.eq(x)],'grupo_edad_common6',g,x)for g in AGE for x in(0,1)]+[est(u[u.SEXO.eq(s)&u.need_severe_common6.eq(x)],'sexo_common6',c=x,s=s)for s in(1,2)for x in(0,1)]
 au=pd.DataFrame(rows);au['n_menor_30']=au.n.lt(30);au['eventos_menor_5']=au.n_eventos.lt(5);au['cv_ge_30pct']=au.cv.ge(.3);au['separacion_potencial']=au.n_eventos.eq(0)|au.n_no.eq(0);au.to_csv(O/'auditoria_dia_comunitario.csv',index=False,encoding='utf-8-sig');rates=au[au.desagregacion.isin(['total_60_mas','common6'])].copy();rates['prob_dia']=rates.tasa;rates.to_csv(O/'tasas_directas_dia_comunitario.csv',index=False,encoding='utf-8-sig')
 md=u.drop(columns='needs_more_care').rename(columns={'dia_comunitario':'needs_more_care'});fold=c3.make_folds(md);mr=[];res={}
 for sp,lab in [('S0','D0: common6'),('M1','D1: common6 + edad')]:
  try:r=c3.model_result(md,sp,ps,df,fold,c1);res[lab]=r;mr.append({**r['metrics'],'modelo':lab,'estimado':True,'motivo_no_estimado':''})
  except Exception as e:mr.append({'modelo':lab,'estimado':False,'motivo_no_estimado':str(e)})
 sup=au[au.desagregacion.eq('grupo_edad_common6')];mr.append({'modelo':'Interacción edad x common6','estimado':False,'motivo_no_estimado':'No evaluada: 57 eventos; estrategia conservadora y soporte insuficiente.'})
 mo=pd.DataFrame(mr); d0=mo[mo.modelo.eq('D0: common6')].iloc[0];d1=mo[mo.modelo.eq('D1: common6 + edad')].iloc[0];chosen='TASA_TOTAL_UNICA' if float(rates[rates.desagregacion.eq('total_60_mas')].cv.iloc[0])<.15 else 'TASAS_DIRECTAS_POR_COMMON6';
 # Con eventos bajos, sólo se aceptaría D1 con ganancia OOF y soporte completo; no se cumple si alguna celda es pequeña.
 if bool(d1.estimado) and not (sup.n_menor_30|sup.eventos_menor_5|sup.separacion_potencial).any() and d1.brier_oof<=d0.brier_oof-.002: chosen='MODELO_LOGISTICO_D1'
 mo['estrategia_seleccionada']=chosen;mo.to_csv(O/'comparacion_modelos_dia_comunitario.csv',index=False,encoding='utf-8-sig')
 if chosen=='TASA_TOTAL_UNICA':out=rates[rates.desagregacion.eq('total_60_mas')][['prob_dia','se','ic95_inf','ic95_sup','cv','precision_cv']].copy();out['need_severe_common6']='TODOS';out['grupo_edad']='CONSTANTE_EN_EDAD'
 elif chosen=='TASAS_DIRECTAS_POR_COMMON6':out=rates[rates.desagregacion.eq('common6')][['need_severe_common6','prob_dia','se','ic95_inf','ic95_sup','cv','precision_cv']].copy();out['grupo_edad']='CONSTANTE_EN_EDAD'
 else:
  out=pd.DataFrame([(g,x)for g in AGE for x in(0,1)],columns=['grupo_edad','need_severe_common6']);X,_=c3.make_design(out,'M1');out['prob_dia']=c3.expit(X@res['D1: common6 + edad']['fit']['beta'])
 out['estrategia']=chosen;out['nota']='Necesidad latente armonizada; P4.14_7 y P4.55_3 siguen rutas conceptualmente no idénticas.';out.to_csv(O/'probabilidades_transportables_dia_comunitario.csv',index=False,encoding='utf-8-sig')
 after=sh(Z);va=pd.DataFrame([ck('universo',len(u)==300 and int(u.dia_comunitario.sum())==57,f'n={len(u)} eventos={int(u.dia_comunitario.sum())}'),ck('tasas_c21',np.isclose(rates[rates.desagregacion.eq('total_60_mas')].tasa.iloc[0],.19048255972677486)and np.isclose(rates[(rates.desagregacion.eq('common6'))&(rates.need_severe_common6.eq(0))].tasa.iloc[0],.13155869226519679)and np.isclose(rates[(rates.desagregacion.eq('common6'))&(rates.need_severe_common6.eq(1))].tasa.iloc[0],.2287245988847026),'reproducidas'),ck('diseno',ps.groupby('EST_DIS').UPM_DIS.nunique().ge(2).all(),f'{df} gl'),ck('hash',before==after,'intacto')]);va.to_csv(O/'validaciones_etapa_g_0.csv',index=False,encoding='utf-8-sig');
 if not va.estado.eq('PASS').all():raise RuntimeError('G.0 fallida')
 rep=f'''# ETAPA G.0 — Auditoría de necesidad latente día/comunitario

Universo reproducido: n={len(u)}, eventos={int(u.dia_comunitario.sum())}. Tasas directas: total {rates[rates.desagregacion.eq('total_60_mas')].tasa.iloc[0]:.3%}; common6=0 {rates[(rates.desagregacion.eq('common6'))&(rates.need_severe_common6.eq(0))].tasa.iloc[0]:.3%}; common6=1 {rates[(rates.desagregacion.eq('common6'))&(rates.need_severe_common6.eq(1))].tasa.iloc[0]:.3%}.

Con 57 eventos se aplica criterio conservador. La auditoría identifica celdas pequeñas, CV altos y posible separación. Los modelos usan logística ponderada y covarianza sándwich por UPM centrada dentro de EST_DIS; OOF agrupa por UPM. Estrategia seleccionada: **{chosen}**.

P4.14_7 y P4.55_3 proceden de rutas distintas y no son conceptualmente idénticas. El indicador armonizado expresa necesidad latente de una modalidad diurna/comunitaria, no demanda de centros de día, uso, plazas ni demanda efectiva. Sexo queda sólo en sensibilidad.

Todas las {len(va)} validaciones PASS. SHA-256 ENASIC: `{before}`. No hubo proyección ni uso de CONAPO, CAAS, CE o DENUE.
''';(O/'reporte_etapa_g_0.md').write_text(rep,encoding='utf-8');(O/'manifest_etapa_g_0.json').write_text(json.dumps({'etapa':'G.0','hash_antes':before,'hash_despues':after,'estrategia':chosen,'n':len(u),'eventos':int(u.dia_comunitario.sum())},ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()

