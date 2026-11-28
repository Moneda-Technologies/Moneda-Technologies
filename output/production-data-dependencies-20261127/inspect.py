"""Read-only dependency probes; never import the application or print secret values."""
import datetime,hashlib,json,pathlib,subprocess,sys
sys.stdout.reconfigure(encoding='utf-8')
OUT=pathlib.Path(__file__).parent
SSH=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=10','-o','StrictHostKeyChecking=yes','-i',str(pathlib.Path.home()/'.ssh/id_ed25519_hostinger_vps'),'athul@187.127.175.69']

def capture(name,script,command='docker exec -i calculator-backend-1 python -B -'):
 start=datetime.datetime.now(datetime.timezone.utc).isoformat()
 p=subprocess.run(SSH+[command],input=(script+'\n').encode(),capture_output=True,timeout=100)
 result=dict(started_utc=start,ended_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),command=command,script=script,exit_code=p.returncode,stdout=p.stdout.decode(errors='replace'),stderr=p.stderr.decode(errors='replace'))
 (OUT/(name+'.json')).write_text(json.dumps(result,indent=2),encoding='utf-8')
 print(name,'exit',p.returncode);print(result['stdout']);print(result['stderr'])

DB_SCRIPT=r'''
import os,json,datetime,urllib.parse,socket,pathlib,collections,re,hashlib
from pymongo import MongoClient
from pymongo.errors import PyMongoError
def emit(k,v):print(json.dumps({k:v},default=str),flush=True)
def safe_error(exc):return {'type':type(exc).__name__,'code':getattr(exc,'code',None),'message':'suppressed to protect connection details'}
uri=os.environ.get('MONGODB_URI','');dbname=os.environ.get('MONGODB_DATABASE','moneda');u=urllib.parse.urlsplit(uri)
emit('utc',datetime.datetime.now(datetime.timezone.utc).isoformat())
emit('configured_database',dbname)
emit('connection_shape',dict(scheme=u.scheme,srv_hostname=u.hostname,credentials_present=bool(u.username and u.password),uri_database_path_present=bool(u.path.strip('/'))))
client=MongoClient(uri,appname='MonedaReadOnlyDependencyAudit',serverSelectionTimeoutMS=10000,connectTimeoutMS=8000,socketTimeoutMS=12000,retryWrites=False,maxPoolSize=2)
try:
 emit('ping_ok',client.admin.command('ping').get('ok')==1)
 hello=client.admin.command('hello')
 emit('topology',dict(type='sharded-mongos' if hello.get('msg')=='isdbgrid' else 'replica-set' if hello.get('setName') else 'standalone-or-load-balanced',set_name=hello.get('setName'),hosts=hello.get('hosts',[]),primary=hello.get('primary'),logical_session_timeout_minutes=hello.get('logicalSessionTimeoutMinutes'),server_time=hello.get('localTime'),tls=client.options.pool_options.tls_context is not None if hasattr(client.options.pool_options,'tls_context') else 'SRV default; not separately introspected'))
 for host in hello.get('hosts',[]):
  hostname=host.rsplit(':',1)[0]
  try:emit('resolved_member',dict(host=hostname,ips=sorted({x[4][0] for x in socket.getaddrinfo(hostname,None)})))
  except Exception as exc:emit('dns_error',safe_error(exc))
 try:
  s=client.admin.command('connectionStatus',showPrivileges=False)['authInfo']
  emit('authentication',dict(authenticated_user_count=len(s.get('authenticatedUsers',[])),roles=[dict(role=x.get('role'),database=x.get('db')) for x in s.get('authenticatedUserRoles',[])]))
 except PyMongoError as exc:emit('authentication_metadata_error',safe_error(exc))
 try:emit('authorized_database_names',sorted(x['name'] for x in client.admin.command('listDatabases',nameOnly=True,authorizedDatabases=True)['databases']))
 except PyMongoError as exc:emit('database_listing_error',safe_error(exc))
 db=client[dbname]
 infos=list(db.list_collections(nameOnly=True));names=sorted(x['name'] for x in infos);emit('collection_names',names)
 for name in names:
  try:emit('collection_inventory',dict(name=name,estimated_documents=db[name].estimated_document_count(maxTimeMS=3000),index_names=[x['name'] for x in db[name].list_indexes()]))
  except PyMongoError as exc:emit('collection_inventory_error',dict(name=name,**safe_error(exc)))
 for name,field in [('quotation_versions','pdf'),('order_versions','pdf'),('order_documents','content_base64')]:
  if name not in names:continue
  expr={'$binarySize':'$'+field} if field=='pdf' else {'$strLenBytes':'$'+field}
  expected='binData' if field=='pdf' else 'string'
  pipeline=[{'$group':{'_id':{'$type':'$'+field},'documents':{'$sum':1},'payload_bytes':{'$sum':{'$cond':[{'$eq':[{'$type':'$'+field},expected]},expr,0]}}}}]
  try:emit('document_payload_summary',dict(collection=name,field=field,groups=list(db[name].aggregate(pipeline,maxTimeMS=8000))))
  except PyMongoError as exc:emit('document_payload_error',dict(collection=name,**safe_error(exc)))
 def resolved_root(key,default):
  p=pathlib.Path(os.environ.get(key,default));return (p if p.is_absolute() else pathlib.Path('/app/backend')/p).resolve()
 upload=resolved_root('UPLOAD_DIRECTORY','/app/backend/uploads')
 emit('resolved_storage_roots',{key:str(resolved_root(key,default)) for key,default in [('UPLOAD_DIRECTORY','/app/backend/uploads'),('PDF_DIRECTORY','/app/backend/generated/quotations'),('DATA_DIRECTORY','/app/backend/data')]})
 if 'company_assets' in names:
  counts=collections.Counter();status=collections.Counter()
  for a in db.company_assets.find({}, {'_id':0,'category':1,'storage_path':1,'thumbnail_path':1,'workdrive_resource_id':1,'sync_status':1}):
   counts['records']+=1;counts['category_'+str(a.get('category','missing'))]+=1;status[str(a.get('sync_status','missing'))]+=1
   counts['workdrive_id_present']+=bool(a.get('workdrive_resource_id'))
   for field in ('storage_path','thumbnail_path'):
    if not a.get(field):counts[field+'_empty']+=1;continue
    p=(upload/str(a[field])).resolve()
    if not p.is_relative_to(upload):counts[field+'_outside_root']+=1
    elif p.is_file():counts[field+'_present']+=1
    else:counts[field+'_missing']+=1
  emit('company_asset_file_reconciliation',dict(counts=counts,sync_status=status))
 if 'users' in names:
  counts=collections.Counter()
  for row in db.users.find({}, {'_id':0,'signature_path':1,'photo_path':1,'profile_photo_path':1}):
   counts['users_scanned']+=1
   for field in ('signature_path','photo_path','profile_photo_path'):
    if not row.get(field):continue
    counts[field+'_references']+=1;p=(upload/str(row[field])).resolve()
    counts[field+('_present' if p.is_relative_to(upload) and p.is_file() else '_missing_or_outside')]+=1
  emit('profile_asset_file_reconciliation',dict(counts))
 if 'integrations' in names:
  fields=['refresh_token_encrypted','refresh_token','access_token','client_secret','encryption_key']
  project={'_id':1,'status':1}
  project.update({key+'_present':{'$and':[{'$ne':[{'$type':'$'+key},'missing']},{'$ne':['$'+key,None]},{'$ne':['$'+key,'']}] } for key in fields})
  try:emit('integration_secret_presence',list(db.integrations.aggregate([{'$match':{'_id':{'$in':['zoho_mail','zoho_workdrive']}}},{'$project':project}],maxTimeMS=5000)))
  except PyMongoError as exc:emit('integration_inventory_error',safe_error(exc))
except Exception as exc:emit('probe_error',safe_error(exc))
finally:client.close()
'''

if __name__=='__main__':capture('remote-mongodb',DB_SCRIPT)
