"""Modelo del gemelo: predicción de e1RM de la próxima sesión de empuje de caderas.
Funciones puras, sin MQTT, para poder validarlas y reutilizarlas en el servicio."""
import numpy as np, pandas as pd
from sklearn.linear_model import Ridge
RESTART=pd.Timestamp('2026-08-30')
def marca_atipicas(s):
    """Sesión atípica: carga máxima muy distinta de la mediana de las 3 sesiones previas."""
    s=s.copy(); s['atipica']=False
    for i in range(3,len(s)):
        ini=i-3
        # no se compara a través de un hueco largo (desentrenamiento): eso es un cambio de régimen, no un dato atípico
        for j in range(i-1,ini-1,-1):
            if (s.t.iloc[j+1]-s.t.iloc[j]).days>30: ini=j+1; break
        if i-ini<3: continue
        med=s.top_kg.iloc[ini:i].median()
        r=s.top_kg.iloc[i]/med
        if r>1.35 or r<0.6: s.iloc[i,s.columns.get_loc('atipica')]=True
    return s
def ewma(x,a=0.5):
    m=x[0]
    for v in x[1:]: m=a*v+(1-a)*m
    return m
def feats(hist_e, hist_t, hist_v):
    gap=(hist_t[-1]-hist_t[-2]).days if len(hist_t)>1 else 3
    return [hist_e[-1], ewma(hist_e), gap, hist_v[-1]/1000.0, hist_e[-1]-hist_e[-2] if len(hist_e)>1 else 0.0]
def pred_last(e): return e[-1]
def pred_ewma(e): return ewma(e)
def pred_damped(e,phi=0.5):
    if len(e)<3: return e[-1]
    sl=np.mean(np.diff(e[-4:])); return e[-1]+phi*sl
def pred_ridge(E,T,V,i,alpha=30.0):
    """Entrena con todos los pares anteriores a i y predice la sesión i."""
    X=[];y=[]
    for j in range(3,i):
        X.append(feats(E[:j],T[:j],V[:j])); y.append(E[j]-E[j-1])
    if len(X)<5: return E[i-1]
    X=np.array(X); mu=X.mean(0); sd=X.std(0)+1e-9
    m=Ridge(alpha=alpha).fit((X-mu)/sd,np.array(y))
    x=(np.array(feats(E[:i],T[:i],V[:i]))-mu)/sd
    return E[i-1]+float(m.predict(x.reshape(1,-1))[0])
def mae(a,b): return float(np.mean(np.abs(np.array(a)-np.array(b))))
def evaluar(sessions_csv='data/sessions.csv', n_test=6):
    s=pd.read_csv(sessions_csv,parse_dates=['t']); s=marca_atipicas(s)
    s=s[s.t>RESTART].reset_index(drop=True)
    E=s.e1rm.values; T=list(s.t); V=s.vol.values
    idx=list(range(4,len(s)))
    res={k:[] for k in ['real','last','ewma','damped','ridge']}
    for i in idx:
        res['real'].append(E[i]); res['last'].append(pred_last(E[:i]))
        res['ewma'].append(pred_ewma(E[:i])); res['damped'].append(pred_damped(E[:i]))
        res['ridge'].append(pred_ridge(E,T,V,i))
    sel=len(idx)-n_test
    out={'n_seleccion':sel,'n_sesiones_post_reinicio':int(len(s)),'n_predicciones':len(idx),'n_test':n_test,'fechas_test':[str(x.date()) for x in s.t.iloc[idx[-n_test:]]]}
    for k in ['last','ewma','damped','ridge']:
        out[f'mae_walkforward_{k}']=round(mae(res['real'],res[k]),2)
        out[f'mae_test_{k}']=round(mae(res['real'][-n_test:],res[k][-n_test:]),2)
    for k in ['last','ewma','damped','ridge']:
        out[f'mae_seleccion_{k}']=round(mae(res['real'][:sel],res[k][:sel]),2)
    out['modelo_elegido_por_seleccion']=min(['ewma','damped','ridge'],key=lambda k:out[f'mae_seleccion_{k}'])
    ok=[not s.atipica.iloc[i] for i in idx]
    for k in ['last','ewma','damped','ridge']:
        out[f'mae_walkforward_sin_atipicas_{k}']=round(mae(np.array(res['real'])[ok],np.array(res[k])[ok]),2)
    out['sesiones_atipicas']=[str(t.date()) for t in s.t[s.atipica]]
    return out,res,s
if __name__=='__main__':
    import json; o,_,_=evaluar(); print(json.dumps(o,indent=1,ensure_ascii=False))
