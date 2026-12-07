"""Servicio del gemelo: escucha las series por MQTT, las guarda en InfluxDB, predice la carga de la
próxima sesión de empuje de caderas, calcula la fatiga por grupo, genera alertas y sirve el panel web."""
import os, json, time, threading, urllib.request, urllib.error, datetime as dt
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import numpy as np, pandas as pd, paho.mqtt.client as mqtt
import model as M
BROKER=os.getenv('MQTT_HOST','localhost'); PORT=int(os.getenv('MQTT_PORT','1883'))
ACTIVO=os.getenv('ACTIVO','atleta01'); T=f'gemelo/{ACTIVO}'
INFLUX=os.getenv('INFLUX_URL','http://localhost:8086'); DB=os.getenv('INFLUX_DB','gemelo')
CORTE=pd.Timestamp(os.getenv('REPLAY_DESDE','2026-10-15')); STALE_S=float(os.getenv('STALE_S','12'))
HTTP_PORT=int(os.getenv('HTTP_PORT','8080')); DATA=os.getenv('DATA','data/sets_clean.csv')
MAIN='Empuje de Caderas (Barra)'; REPS_OBJ=8
lock=threading.Lock()
S={'sets':[], 'sesiones':[], 'pred':None, 'comparativa':[], 'alertas':[], 'fatiga':{}, 'calidad':{'0':0,'1':0,'2':0},
   'ultimo_msg':None, 'replayer':'desconocido', 'influx':'sin_datos', 'sesion_actual':None, 'ahora_evento':None, 'recomendacion':None}
alertas_activas=set()
def influx_write(lines):
    try:
        req=urllib.request.Request(f'{INFLUX}/write?db={DB}&precision=ns',data='\n'.join(lines).encode(),method='POST')
        urllib.request.urlopen(req,timeout=3); S['influx']='ok'
    except Exception as e: S['influx']=f'error: {type(e).__name__}'
def ns(ts): return int(pd.Timestamp(ts).value)   # los ts_evento del histórico son naive: se tratan como UTC
def esc(s): return str(s).replace(' ','\\ ').replace(',','\\,').replace('=','\\=')
def alerta(codigo,texto,nivel='aviso',activa=True):
    """Histéresis simple: solo se registra al activarse y al normalizarse (no repite mientras dura)."""
    with lock:
        if activa and codigo in alertas_activas:
            for a in S['alertas']:
                if a['codigo']==codigo and a['estado']=='activa': a['texto']=texto; break
        elif activa and codigo not in alertas_activas:
            alertas_activas.add(codigo); S['alertas'].insert(0,{'hora':dt.datetime.now().strftime('%H:%M:%S'),'codigo':codigo,'nivel':nivel,'texto':texto,'estado':'activa'})
            influx_write([f'alertas,codigo={esc(codigo)},nivel={nivel} texto="{texto}",valor=1 {time.time_ns()}'])
        elif not activa and codigo in alertas_activas:
            alertas_activas.discard(codigo)
            for a in S['alertas']:
                if a['codigo']==codigo and a['estado']=='activa': a['estado']='resuelta'
            S['alertas'].insert(0,{'hora':dt.datetime.now().strftime('%H:%M:%S'),'codigo':codigo,'nivel':'info','texto':'normalizada: '+texto,'estado':'normal'})
            influx_write([f'alertas,codigo={esc(codigo)},nivel=info texto="normalizada",valor=0 {time.time_ns()}'])
        S['alertas']=S['alertas'][:30]
def cargar_historial():
    d=pd.read_csv(DATA,parse_dates=['t']); S['hist']=d[d.t<CORTE].copy()
    S['sets']=[]  # se alimenta con lo que llega en directo
    sess=pd.read_csv(DATA.replace('sets_clean','sessions'),parse_dates=['t']); S['sess']=sess[sess.t<CORTE].copy()
    S['sess']['calidad_min']=S['sess'].get('calidad_min',0)
def serie_sesiones():
    s=S['sess'].copy().sort_values('t'); s=M.marca_atipicas(s); return s
def fatiga(ahora):
    """ACWR por grupo: carga de los últimos 7 días / media semanal de los últimos 28 días."""
    h=S['hist']; live=pd.DataFrame(S['sets']) if S['sets'] else pd.DataFrame(columns=['t','grupo','vol','q'])
    if len(live): live['t']=pd.to_datetime(live['t'])
    d=pd.concat([h[['t','grupo','vol','q']],live[['t','grupo','vol','q']]]) if len(live) else h[['t','grupo','vol','q']]
    d=d[d.q==0]; out={}
    for g in ['gluteo','cuadriceps','femoral']:
        x=d[d.grupo==g]
        ag=x[(x.t>ahora-pd.Timedelta(days=7))&(x.t<=ahora)].vol.sum()
        cr=x[(x.t>ahora-pd.Timedelta(days=28))&(x.t<=ahora)].vol.sum()/4.0
        acwr=None if cr<=0 else round(float(ag/cr),2)
        est='sin datos' if acwr is None else ('carga baja' if acwr<0.8 else 'óptima' if acwr<=1.3 else 'atención' if acwr<=1.5 else 'riesgo')
        out[g]={'acwr':acwr,'estado':est,'aguda':round(float(ag)),'cronica_semanal':round(float(cr))}
    return out
def recomendar(e1rm):
    kg=e1rm/(1+REPS_OBJ/30.0); return round(kg/2.5)*2.5
def meseta(s):
    x=s[~s.atipica].tail(5)
    if len(x)<5: return False
    pend=np.polyfit(range(5),x.e1rm.values,1)[0]
    return bool(pend<1.0 and x.top_kg.max()<=x.top_kg.iloc[0]+2.5)   # e1RM sin subir y carga máxima sin superar la de hace 5 sesiones
def fin_sesion(ses,ts):
    with lock:
        live=pd.DataFrame([r for r in S['sets'] if r['sesion']==ses and r['ejercicio']==MAIN and r['q']==0])
        if len(live)==0:
            S['ahora_evento']=pd.Timestamp(ts); S['fatiga']=fatiga(pd.Timestamp(ts)); return
        e1=float((live.kg*(1+live.reps/30.0)).max()); vol=float((live.kg*live.reps).sum())
        fila={'t':pd.Timestamp(ses),'sets':len(live),'top_kg':float(live.kg.max()),'e1rm':e1,'vol':vol,'calidad_min':int(live.q.max())}
        S['sess']=pd.concat([S['sess'],pd.DataFrame([fila])],ignore_index=True)
        s=serie_sesiones(); p=S['pred']
        if p is not None:
            err=round(e1-p['e1rm_pred'],1)
            S['comparativa'].append({'sesion':ses[:10],'e1rm_pred':p['e1rm_pred'],'e1rm_real':round(e1,1),'error':err,'atipica':bool(s.atipica.iloc[-1])})
        post=s[s.t>M.RESTART].reset_index(drop=True)
        E=post.e1rm.values; Ts=list(post.t); V=post.vol.values; n=len(E)
        ep=M.pred_ridge(E,Ts,V,n); base=float(E[-1])
        S['pred']={'para_sesion':'siguiente','e1rm_pred':round(float(ep),1),'baseline_ultima':round(base,1),'carga_recomendada_kg':recomendar(ep),
                   'basado_en':str(Ts[-1].date()),'n_sesiones_modelo':int(n)}
        S['ahora_evento']=pd.Timestamp(ts); S['fatiga']=fatiga(pd.Timestamp(ts))
        S['serie_e1rm']=[{'t':str(t.date()),'e1rm':round(float(v),1),'atipica':bool(a)} for t,v,a in zip(s.t,s.e1rm,s.atipica)]
        msta=meseta(s)
        influx_write([f'prediccion,activo={ACTIVO} e1rm_pred={ep:.2f},e1rm_real={e1:.2f},carga_kg={S["pred"]["carga_recomendada_kg"]} {time.time_ns()}']+
          [f'fatiga,activo={ACTIVO},grupo={g} acwr={v["acwr"] if v["acwr"] is not None else -1} {time.time_ns()}' for g,v in S['fatiga'].items()])
    alerta('meseta','Meseta: el e1RM lleva 5 sesiones sin subir. Considera descarga o variar el estímulo.',activa=msta)
    f=S['fatiga']
    riesgo=[g for g,v in f.items() if v['estado'] in('atención','riesgo')]
    alerta('fatiga','Fatiga acumulada alta en: '+', '.join(riesgo),nivel='alta',activa=bool(riesgo))
def on_serie(m):
    ts=pd.Timestamp(m['ts_evento']); kg=m['kg'] or 0; reps=m['reps'] or 0
    fila={'t':ts,'sesion':m['sesion'],'ejercicio':m['ejercicio'],'grupo':m['grupo'],'kg':kg,'reps':reps,
          'vol':0 if m['calidad']==2 else kg*reps,'q':m['calidad']}
    with lock:
        S['sets'].append(fila); S['calidad'][str(m['calidad'])]+=1; S['ultimo_msg']=time.time(); S['ahora_evento']=ts
    retraso=(dt.datetime.now(dt.timezone.utc)-pd.Timestamp(m['ts_ingesta'])).total_seconds()
    influx_write([f'serie,activo={ACTIVO},ejercicio={esc(m["ejercicio"])},grupo={m["grupo"]},calidad={m["calidad"]} kg={float(kg)},reps={int(reps)},retraso_s={retraso:.3f} {ns(ts)}'])
    if m['calidad']==1:
        S['buenas_seguidas']=0; alerta('dato_atipico',f'Dato atípico en {m["ejercicio"]}: {kg} kg. Excluido del modelo.',nivel='aviso',activa=True)
    elif m['calidad']==0:
        S['buenas_seguidas']=S.get('buenas_seguidas',0)+1
        if S['buenas_seguidas']>=10: alerta('dato_atipico','dato atípico',activa=False)   # histéresis: se normaliza tras 10 series buenas seguidas
    alerta('dato_obsoleto','Sin datos recientes del sensor','alta',activa=False)
def on_message(c,u,msg):
    try: p=json.loads(msg.payload)
    except Exception: return
    tema=msg.topic.split('/')[-1]
    if tema=='serie': on_serie(p)
    elif tema=='sesion':
        with lock: S['sesion_actual']=p['sesion'] if p['evento']=='inicio' else None
        if p['evento']=='fin': fin_sesion(p['sesion'],p['ts_evento'])
    elif tema=='estado':
        nuevo=p.get('replayer','?')
        if nuevo=='corriendo' and S['replayer']!='corriendo': inicializar()   # nueva pasada: estado limpio
        S['replayer']=nuevo
    if c and tema in('serie','sesion'): publicar(c)
def publicar(c):
    with lock: out={k:S[k] for k in ['pred','fatiga','alertas']}
    c.publish(f'{T}/twin/resumen',json.dumps(out,default=str),qos=0,retain=True)
def vigilante(c):
    while True:
        time.sleep(1)
        corriendo=S['replayer'] in ('corriendo','caido')   # 'caido' = last will del replayer: el activo se ha desconectado
        if S['ultimo_msg'] and corriendo:
            obsoleto=(time.time()-S['ultimo_msg'])>STALE_S
            if obsoleto: alerta('dato_obsoleto','Sin datos recientes del sensor (más de %d s)'%STALE_S,'alta',True)
def estado_api():
    with lock:
        return {'replayer':S['replayer'],'influx':S['influx'],'sesion_actual':S['sesion_actual'],'ahora_evento':str(S['ahora_evento']),
                'pred':S['pred'],'fatiga':S['fatiga'],'alertas':S['alertas'][:12],'comparativa':S['comparativa'],'calidad':S['calidad'],
                'serie_e1rm':S.get('serie_e1rm',[]),'segundos_sin_datos':None if not S['ultimo_msg'] else round(time.time()-S['ultimo_msg'],1)}
def servidor(c):
    html=open(os.path.join(os.path.dirname(__file__),'panel.html'),encoding='utf-8').read().encode()
    class H(BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def do_GET(self):
            if self.path.startswith('/api/estado'):
                b=json.dumps(estado_api(),default=str).encode(); ct='application/json'
            elif self.path=='/salud': b=b'ok'; ct='text/plain'
            else: b=html; ct='text/html; charset=utf-8'
            self.send_response(200); self.send_header('Content-Type',ct); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_POST(self):
            cmd=self.path.rsplit('/',1)[-1]
            if cmd in('pausa','reanudar','atipico','reiniciar'): c.publish(f'{T}/cmd',cmd,qos=1)
            self.send_response(204); self.end_headers()
    ThreadingHTTPServer(('0.0.0.0',HTTP_PORT),H).serve_forever()
def inicializar():
    """Estado de partida: histórico anterior al corte y predicción inicial. También se usa al reiniciar la demo."""
    with lock:
        cargar_historial(); S['comparativa']=[]; S['alertas']=[]; alertas_activas.clear(); S['calidad']={'0':0,'1':0,'2':0}; S['buenas_seguidas']=0
        s=serie_sesiones(); post=s[s.t>M.RESTART].reset_index(drop=True)
        ep=M.pred_ridge(post.e1rm.values,list(post.t),post.vol.values,len(post))
        S['pred']={'para_sesion':'siguiente','e1rm_pred':round(float(ep),1),'baseline_ultima':round(float(post.e1rm.values[-1]),1),
                   'carga_recomendada_kg':recomendar(ep),'basado_en':str(post.t.iloc[-1].date()),'n_sesiones_modelo':int(len(post))}
        S['fatiga']=fatiga(CORTE); S['serie_e1rm']=[{'t':str(t),'e1rm':round(float(v),1),'atipica':bool(a)} for t,v,a in zip(s.t.dt.date,s.e1rm,s.atipica)]
if __name__=='__main__':
    c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=f'twin-{ACTIVO}'); c.on_message=on_message
    print(f'[twin] conectando a MQTT {BROKER}:{PORT}',flush=True)
    for i in range(60):
        try: c.connect(BROKER,PORT,30); break
        except OSError as e:
            print(f'[twin] intento {i+1}: {e}',flush=True); time.sleep(1)
    else: raise SystemExit('no hay broker MQTT')
    print('[twin] conectado a MQTT',flush=True)
    c.subscribe(f'{T}/#'); c.loop_start()
    inicializar(); print('[twin] historial cargado; sirviendo panel',flush=True)
    threading.Thread(target=vigilante,args=(c,),daemon=True).start()
    servidor(c)
