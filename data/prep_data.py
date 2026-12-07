"""Limpia el export de Hevy y marca la calidad de cada serie.
Entrada: workout_data.csv (export de Hevy). Salida: data/sets_clean.csv, data/sessions.csv
Se descartan description y exercise_notes (pueden contener nombres de terceros)."""
import re, sys, pandas as pd, numpy as np
MES={'ene':1,'feb':2,'mar':3,'abr':4,'may':5,'jun':6,'jul':7,'ago':8,'sep':9,'oct':10,'nov':11,'dic':12}
def ts(s):
    m=re.match(r'(\d+) (\w+) (\d+), (\d+):(\d+)',s)
    return pd.Timestamp(int(m[3]),MES[m[2]],int(m[1]),int(m[4]),int(m[5]))
GRUPO={'Empuje de Caderas (Barra)':'gluteo','Empuje de Caderas':'gluteo','Peso Muerto (Barra)':'femoral',
 'Peso Muerto (Mancuerna)':'femoral','Sentadilla Búlgara (Mancuerna)':'cuadriceps','Sentadilla Búlgara (Barra)':'cuadriceps',
 'Sentadilla (Máquina Smith)':'cuadriceps','Press de Piernas':'cuadriceps','Extensión de Pierna':'cuadriceps',
 'Curl de Piernas Acostado (Máquina)':'femoral','Curl de Pierna Sentado':'femoral','Patada de Glúteo con Cable':'gluteo',
 'Abducción de Cadera (Máquina)':'gluteo','Zancada Invertida (Mancuerna)':'cuadriceps','Sentadilla Goblet':'cuadriceps'}
MAIN='Empuje de Caderas (Barra)'
def main(src='workout_data.csv', out='data'):
    d=pd.read_csv(src)
    d=d.drop(columns=['description','exercise_notes','superset_id','rpe'],errors='ignore')
    d['t']=d.start_time.map(ts); d['t_end']=d.end_time.map(ts)
    d=d[d.exercise_title.isin(GRUPO)].copy()
    d['grupo']=d.exercise_title.map(GRUPO)
    d['sesion']=d.t.dt.strftime('%Y-%m-%dT%H:%M')
    # calidad: 0 buena, 1 sospechosa (atípica), 2 mala (falta peso o repeticiones)
    d['q']=0
    d.loc[d.weight_kg.isna()|d.reps.isna(),'q']=2
    for (ses,ex),g in d[d.q==0].groupby(['sesion','exercise_title']):
        med=g.weight_kg.median()
        if len(g)>=3:
            bad=g.index[(g.weight_kg>1.25*med)|(g.weight_kg<0.5*med)]
            d.loc[bad,'q']=1
    d['e1rm']=np.where(d.q<2, d.weight_kg*(1+d.reps/30.0), np.nan)
    d['vol']=np.where(d.q<2, d.weight_kg*d.reps, 0.0)
    d.sort_values(['t','exercise_title','set_index']).to_csv(f'{out}/sets_clean.csv',index=False)
    h=d[(d.exercise_title==MAIN)&(d.q==0)]
    s=h.groupby('t').agg(sets=('reps','size'),top_kg=('weight_kg','max'),e1rm=('e1rm','max'),
        vol=('vol','sum'),calidad_min=('q','max')).reset_index()
    s.to_csv(f'{out}/sessions.csv',index=False)
    print('series',len(d),'sesiones_totales',d.sesion.nunique(),'sesiones_hipthrust',len(s))
    print(d.q.value_counts().to_dict())
if __name__=='__main__':
    main(sys.argv[1] if len(sys.argv)>1 else 'workout_data.csv')
