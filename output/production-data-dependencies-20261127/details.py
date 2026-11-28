from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).parent))
from inspect import capture

SCRIPT=r'''
import os,json,datetime,base64,hashlib,collections,pathlib
from pymongo import MongoClient
from cryptography.fernet import Fernet
def emit(k,v):print(json.dumps({k:v},default=str),flush=True)
emit('utc',datetime.datetime.now(datetime.timezone.utc).isoformat())
client=MongoClient(os.environ['MONGODB_URI'],appname='MonedaReadOnlyDependencyDetail',serverSelectionTimeoutMS=10000,socketTimeoutMS=12000,retryWrites=False,maxPoolSize=2);db=client[os.environ.get('MONGODB_DATABASE','moneda')]
key=os.environ.get('INTEGRATION_ENCRYPTION_KEY') or os.environ.get('SECRET_KEY') or os.environ.get('FLASK_SECRET_KEY') or ''
cipher=Fernet(base64.urlsafe_b64encode(hashlib.sha256(('moneda-zoho-v1:'+key).encode()).digest()))
for row in db.integrations.find({'_id':{'$in':['zoho_mail','zoho_workdrive']}},{'_id':1,'status':1,'refresh_token_encrypted':1}):
 try:
  decrypted=cipher.decrypt(str(row.get('refresh_token_encrypted') or '').encode());ok=bool(decrypted);del decrypted
  emit('oauth_decryption_check',dict(integration=row['_id'],status=row.get('status'),decrypted_nonempty=ok,key_source='INTEGRATION_ENCRYPTION_KEY' if os.environ.get('INTEGRATION_ENCRYPTION_KEY') else 'SECRET_KEY' if os.environ.get('SECRET_KEY') else 'FLASK_SECRET_KEY',remote_token_validity_tested=False))
 except Exception as exc:emit('oauth_decryption_check',dict(integration=row['_id'],decrypted_nonempty=False,error_type=type(exc).__name__))
secret_names=['SECRET_KEY','FLASK_SECRET_KEY','INTEGRATION_ENCRYPTION_KEY','ZOHO_CLIENT_ID','ZOHO_CLIENT_SECRET','ZOHO_REFRESH_TOKEN','ZOHO_WORKDRIVE_CLIENT_ID','ZOHO_WORKDRIVE_CLIENT_SECRET','ZOHO_WORKDRIVE_REFRESH_TOKEN','EXCHANGE_RATE_API_KEY','IP_GEO_API_KEY','WHATSAPP_API_TOKEN','MONGODB_URI']
emit('required_secret_presence',{k:bool(os.environ.get(k)) for k in secret_names})
for name,field in [('quotation_versions','pdf'),('order_versions','pdf'),('order_documents','content_base64')]:
 counts=collections.Counter();checks=[]
 for row in db[name].find({}, {'_id':1,field:1,'signature_snapshot.content':1}):
  counts['records']+=1;value=row.get(field)
  try:
   data=base64.b64decode(value,validate=True) if field=='content_base64' and isinstance(value,str) else bytes(value) if isinstance(value,(bytes,bytearray)) else b''
   counts['nonempty']+=bool(data);counts['pdf_header_valid']+=data.startswith(b'%PDF-');counts['pdf_eof_marker_present']+=b'%%EOF' in data[-1024:];counts['bytes']+=len(data)
   checks.append(dict(record_id_sha256=hashlib.sha256(str(row['_id']).encode()).hexdigest(),payload_sha256=hashlib.sha256(data).hexdigest(),bytes=len(data)))
  except Exception as exc:counts['decoding_errors']+=1
  signature=(row.get('signature_snapshot') or {}).get('content');counts['embedded_signature_bytes_present']+=bool(signature)
 emit('pdf_payload_integrity',dict(collection=name,counts=counts,checksums=checks))
counts=collections.Counter();statuses={}
for row in db.users.find({}, {'_id':0,'photo_workdrive_resource_id':1,'signature_workdrive_resource_id':1,'photo_workdrive_sync_status':1,'signature_workdrive_sync_status':1}):
 for asset in ('photo','signature'):
  counts[asset+'_workdrive_resource_id_present']+=bool(row.get(asset+'_workdrive_resource_id'))
  status=row.get(asset+'_workdrive_sync_status')
  if status:counts[asset+'_status_'+str(status)]+=1
emit('correct_profile_workdrive_fields',dict(counts))
for name in ('repair_backups',):
 rows=list(db[name].aggregate([{'$project':{'_id':0,'field_names':{'$map':{'input':{'$objectToArray':'$$ROOT'},'as':'f','in':'$$f.k'}},'created_at':1,'timestamp':1}}],maxTimeMS=5000));emit('internal_backup_record_shape',dict(collection=name,records=rows))
try:emit('server_version',client.admin.command('buildInfo').get('version'))
except Exception as exc:emit('server_version_error',type(exc).__name__)
client.close()
'''

if __name__=='__main__':capture('secrets-and-payload-integrity',SCRIPT)
