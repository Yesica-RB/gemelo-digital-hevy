"""Replayer: reproduce por MQTT las series reales del histórico como si llegaran de un sensor.
Cada mensaje lleva el reloj del suceso (ts_evento), el reloj de llegada (ts_ingesta) y una marca de calidad.
Órdenes (tema gemelo/atleta01/cmd): pausa, reanudar, atipico, reiniciar."""
import os, json, time, threading, datetime as dt, pandas as pd, paho.mqtt.client as mqtt
BROKER=os.getenv('MQTT_HOST','localhost'); PORT=int(os.getenv('MQTT_PORT','1883'))
ACTIVO=os.getenv('ACTIVO','atleta01'); T=f'gemelo/{ACTIVO}'
DESDE=pd.Timestamp(os.getenv('REPLAY_DESDE','2026-10-15'))
DT_SERIE=float(os.getenv('DT_SERIE','0.6')); DT_SESION=float(os.getenv('DT_SESION','4'))
DATA=os.getenv('DATA','data/sets_clean.csv'); BUCLE=os.getenv('BUCLE','0')=='1'
SEP_SERIES_MIN=3   # supuesto documentado: el export de Hevy no trae la hora de cada serie, solo el inicio de la sesión
estado={'pausa':False,'atipico':False,'reiniciar':False}
def on_msg(c,u,m):
    cmd=m.payload.decode().strip()
    if cmd=='pausa': estado['pausa']=True
    elif cmd=='reanudar': estado['pausa']=False
    elif cmd=='atipico': estado['atipico']=True
    elif cmd=='reiniciar': estado['reiniciar']=True
def conectar():
    c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f'replayer-{ACTIVO}')
    c.will_set(f'{T}/estado',json.dumps({'replayer':'caido'}),retain=True)
    for _ in range(60):
        try: c.connect(BROKER,PORT,30); break
        except OSError: time.sleep(1)
    else: raise SystemExit('no hay broker MQTT')
    c.on_message=on_msg; c.subscribe(f'{T}/cmd'); c.loop_start(); return c
def pub(c,tema,obj,retain=False): c.publish(f'{T}/{tema}',json.dumps(obj,default=str),qos=1,retain=retain)
def esperar():
    while estado['pausa'] and not estado['reiniciar']: time.sleep(0.2)
def pasada(c):
    d=pd.read_csv(DATA,parse_dates=['t']); d=d[d.t>=DESDE].sort_values(['t','set_index'])
    pub(c,'estado',{'replayer':'corriendo','desde':str(DESDE.date())},retain=True)
    for ses,g in d.groupby('t',sort=True):
        pub(c,'sesion',{'evento':'inicio','sesion':str(ses),'ts_evento':str(ses)})
        k=0
        for _,r in g.iterrows():
            if estado['reiniciar']: return
            esperar()
            kg=None if pd.isna(r.weight_kg) else float(r.weight_kg); reps=None if pd.isna(r.reps) else int(r.reps)
            q=int(r.q)
            if estado['atipico'] and r.exercise_title=='Empuje de Caderas (Barra)' and kg:
                kg=kg*2.0; q=1; estado['atipico']=False   # dato atípico inyectado
            pub(c,'serie',{'sesion':str(ses),'ejercicio':r.exercise_title,'grupo':r.grupo,'set':int(r.set_index),
                'ts_evento':str(ses+pd.Timedelta(minutes=SEP_SERIES_MIN*k)),'ts_ingesta':dt.datetime.now(dt.timezone.utc).isoformat(),
                'kg':kg,'reps':reps,'rpe':None,'calidad':q})
            k+=1; time.sleep(DT_SERIE)
        pub(c,'sesion',{'evento':'fin','sesion':str(ses),'ts_evento':str(ses+pd.Timedelta(minutes=SEP_SERIES_MIN*k))})
        time.sleep(DT_SESION)
    pub(c,'estado',{'replayer':'terminado'},retain=True)
if __name__=='__main__':
    c=conectar()
    while True:
        estado['reiniciar']=False; pub(c,'estado',{'replayer':'reiniciando'},retain=True); time.sleep(0.5); pasada(c)
        if not BUCLE and not estado['reiniciar']:
            while not estado['reiniciar']: time.sleep(0.5)   # espera a "reiniciar" tras terminar
