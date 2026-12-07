"""Genera maqueta/atleta_hip_thrust.gltf (glTF 2.0): maqueta digital esquemática del atleta en empuje de caderas.
Cada grupo muscular es un nodo con nombre (gluteo, cuadriceps, femoral) que el panel puede colorear según el ACWR.
Unidades: metros. Es una maqueta simplificada (cajas), no un escaneado."""
import json, base64, struct, os
def caja(cx,cy,cz,sx,sy,sz):
    x,y,z=sx/2,sy/2,sz/2
    caras=[((0,0,1),[(-x,-y,z),(x,-y,z),(x,y,z),(-x,y,z)]),((0,0,-1),[(x,-y,-z),(-x,-y,-z),(-x,y,-z),(x,y,-z)]),
           ((1,0,0),[(x,-y,z),(x,-y,-z),(x,y,-z),(x,y,z)]),((-1,0,0),[(-x,-y,-z),(-x,-y,z),(-x,y,z),(-x,y,-z)]),
           ((0,1,0),[(-x,y,z),(x,y,z),(x,y,-z),(-x,y,-z)]),((0,-1,0),[(-x,-y,-z),(x,-y,-z),(x,-y,z),(-x,-y,z)])]
    P=[];N=[];I=[]
    for n,vs in caras:
        b=len(P)
        for v in vs: P.append((v[0]+cx,v[1]+cy,v[2]+cz)); N.append(n)
        I+= [b,b+1,b+2,b,b+2,b+3]
    return P,N,I
piezas=[ # nombre, centro, tamaño, color RGBA
 ('banco',(0,0.22,-0.35),(0.30,0.44,0.60),(0.35,0.35,0.38,1)),
 ('torso',(0,0.52,-0.20),(0.34,0.16,0.50),(0.80,0.70,0.62,1)),
 ('cabeza',(0,0.62,-0.55),(0.18,0.20,0.20),(0.80,0.70,0.62,1)),
 ('gluteo',(0,0.42,0.12),(0.34,0.20,0.22),(0.60,0.80,0.60,1)),
 ('femoral',(0,0.36,0.38),(0.20,0.12,0.34),(0.60,0.80,0.60,1)),
 ('cuadriceps',(0,0.52,0.40),(0.22,0.14,0.36),(0.60,0.80,0.60,1)),
 ('gemelo_tibia',(0,0.28,0.70),(0.14,0.46,0.14),(0.80,0.70,0.62,1)),
 ('barra',(0,0.62,0.12),(1.20,0.04,0.04),(0.15,0.15,0.15,1)),
 ('suelo',(0,-0.01,0.2),(2.0,0.02,2.0),(0.85,0.85,0.88,1))]
buf=bytearray(); bv=[];ac=[];mesh=[];mat=[];nodes=[]
for i,(nom,c,s,col) in enumerate(piezas):
    P,N,I=caja(*c,*s); o=len(buf)
    for p in P: buf+=struct.pack('<3f',*p)
    for n in N: buf+=struct.pack('<3f',*n)
    oi=len(buf)
    for k in I: buf+=struct.pack('<H',k)
    buf+=b'\0\0'[:(4-len(buf)%4)%4]
    b0=len(bv); bv+= [{'buffer':0,'byteOffset':o,'byteLength':len(P)*12,'target':34962},{'buffer':0,'byteOffset':o+len(P)*12,'byteLength':len(N)*12,'target':34962},{'buffer':0,'byteOffset':oi,'byteLength':len(I)*2,'target':34963}]
    a0=len(ac)
    mn=[min(p[j] for p in P) for j in range(3)]; mx=[max(p[j] for p in P) for j in range(3)]
    ac+=[{'bufferView':b0,'componentType':5126,'count':len(P),'type':'VEC3','min':mn,'max':mx},{'bufferView':b0+1,'componentType':5126,'count':len(N),'type':'VEC3'},{'bufferView':b0+2,'componentType':5123,'count':len(I),'type':'SCALAR'}]
    mat.append({'name':nom,'pbrMetallicRoughness':{'baseColorFactor':list(col),'metallicFactor':0.1,'roughnessFactor':0.8}})
    mesh.append({'name':nom,'primitives':[{'attributes':{'POSITION':a0,'NORMAL':a0+1},'indices':a0+2,'material':i}]})
    ID={'banco':'EQ-BANCO-01','torso':'ATL-TOR-01','cabeza':'ATL-CAB-01','gluteo':'ATL-GLU-01','femoral':'ATL-FEM-01','cuadriceps':'ATL-CUA-01','gemelo_tibia':'ATL-PIE-01','barra':'EQ-BARRA-01','suelo':'ENT-SUELO-01'}
    TAG={'gluteo':'fatiga.gluteo.acwr','femoral':'fatiga.femoral.acwr','cuadriceps':'fatiga.cuadriceps.acwr'}
    ex={'id':ID[nom],'rol':'grupo_muscular' if nom in TAG else 'estructura'}
    if nom in TAG: ex['tag']=TAG[nom]
    nodes.append({'name':nom,'mesh':i,'extras':ex})
g={'asset':{'version':'2.0','generator':'generar_gltf.py','extras':{'descripcion':'Maqueta esquematica del empuje de caderas'}},
 'scene':0,'scenes':[{'nodes':list(range(len(nodes)))}],'nodes':nodes,'meshes':mesh,'materials':mat,'accessors':ac,'bufferViews':bv,
 'buffers':[{'byteLength':len(buf),'uri':'data:application/octet-stream;base64,'+base64.b64encode(bytes(buf)).decode()}]}
out=os.path.join(os.path.dirname(__file__),'atleta_hip_thrust.gltf'); json.dump(g,open(out,'w')); print(out,len(buf),'bytes')
