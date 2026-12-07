"""Verificación de la cadena completa (se ejecuta con el stack en marcha): python tests/verificacion.py
Cada punto imprime OK/FALLO. Código de salida 0 solo si todo pasa."""
import os, sys, json, time, urllib.request, threading
import paho.mqtt.client as mqtt
H=os.getenv('MQTT_HOST','localhost'); P=int(os.getenv('MQTT_PORT','1883')); WEB=os.getenv('WEB','http://localhost:8080')
T='gemelo/'+os.getenv('ACTIVO','atleta01'); res=[]
def check(n,ok,det=''):
    res.append(ok); print(f"[{'OK' if ok else 'FALLO'}] {n} {det}")
def api(): return json.loads(urllib.request.urlopen(WEB+'/api/estado',timeout=5).read())
def cmd(c,x): c.publish(f'{T}/cmd',x,qos=1).wait_for_publish()
def esperar(f,t=20):
    f0=time.time()
    while time.time()-f0<t:
        try:
            if f(): return True
        except Exception: pass
        time.sleep(0.5)
    return False
msgs=[]; ret={}
def on(c,u,m):
    try: p=json.loads(m.payload)
    except Exception: return
    if m.topic.endswith('/serie'): msgs.append(p)
    if m.retain: ret[m.topic]=p
c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2); c.on_message=on
try: c.connect(H,P,10); ok=True
except Exception as e: ok=False
check('1. El broker MQTT acepta conexiones',ok)
if not ok: sys.exit(1)
c.subscribe(f'{T}/#'); c.loop_start()
cmd(c,'reiniciar'); cmd(c,'reanudar')
check('2. La planta (replayer) publica series',esperar(lambda:len(msgs)>=5,30),f'({len(msgs)} mensajes)')
campos={'ts_evento','ts_ingesta','kg','reps','calidad','ejercicio','grupo','sesion'}
check('3. Cada mensaje lleva reloj del suceso, reloj de llegada y calidad',all(campos<=set(m) for m in msgs))
check('4. La calidad solo toma valores 0, 1 o 2',all(m['calidad'] in (0,1,2) for m in msgs))
check('5. El estado del replayer está retenido en el broker',esperar(lambda:any(k.endswith('/estado') for k in ret),10))
check('6. El gemelo responde en /salud',urllib.request.urlopen(WEB+'/salud',timeout=5).read()==b'ok')
s=api()
check('7. El gemelo publica una predicción con carga recomendada',bool(s['pred']) and s['pred']['carga_recomendada_kg']>0,str(s['pred']))
check('8. El gemelo calcula la fatiga de los tres grupos',set(s['fatiga'])=={'gluteo','cuadriceps','femoral'})
check('9. Los datos se guardan en InfluxDB',esperar(lambda:api()['influx']=='ok',15),f"(estado: {api()['influx']})")
q1=api()['calidad']['1']; cmd(c,'atipico')
check('10. Un dato atípico inyectado se marca con calidad 1 y salta la alerta',esperar(lambda:api()['calidad']['1']>q1 and any(a['codigo']=='dato_atipico' and a['estado']=='activa' for a in api()['alertas']),30))
cmd(c,'pausa')
check('11. Si se cortan los datos salta la alarma de dato obsoleto',esperar(lambda:any(a['codigo']=='dato_obsoleto' and a['estado']=='activa' for a in api()['alertas']),30))
cmd(c,'reanudar')
check('12. Al volver los datos la alarma de dato obsoleto se normaliza',esperar(lambda:not any(a['codigo']=='dato_obsoleto' and a['estado']=='activa' for a in api()['alertas']),30))
v=json.load(open(os.path.join(os.path.dirname(__file__),'..','data','validacion.json')))
mejora=100*(1-v['mae_test_ridge']/v['mae_test_last'])
check('13. El modelo elegido por selección mejora al baseline en test (informativo)',v['mae_test_ridge']<v['mae_test_last'],f"(MAE {v['mae_test_ridge']} kg frente a {v['mae_test_last']} kg: {mejora:.0f} % de mejora, {v['n_test']} sesiones)")
print(f"\n{sum(res)}/{len(res)} puntos correctos"); sys.exit(0 if all(res) else 1)
