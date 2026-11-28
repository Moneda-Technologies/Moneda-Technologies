"""Read-only SSH collection; sensitive values are reduced on the host before output."""
import datetime, hashlib, json, pathlib, subprocess, sys
sys.stdout.reconfigure(encoding='utf-8')
OUT=pathlib.Path(__file__).parent
SSH=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=10','-o','StrictHostKeyChecking=yes','-i',str(pathlib.Path.home()/'.ssh/id_ed25519_hostinger_vps'),'athul@187.127.175.69']

def collect(name,script,python=False):
    start=datetime.datetime.now(datetime.timezone.utc).isoformat()
    p=subprocess.run(SSH+['python3 -' if python else 'bash -s'],input=(script+'\n').encode(),capture_output=True,timeout=50)
    d=dict(started_utc=start,ended_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),command=script,exit_code=p.returncode,stdout=p.stdout.decode(errors='replace'),stderr=p.stderr.decode(errors='replace'))
    (OUT/(name+'.json')).write_text(json.dumps(d,indent=2),encoding='utf-8')
    print(name,'exit',p.returncode);print(d['stdout']);print(d['stderr'])

if __name__=='__main__':
    collect('safe-runtime-inventory',r'''
import datetime,json,pathlib,subprocess,re,os,urllib.parse,stat,hashlib
def run(args):
 p=subprocess.run(args,capture_output=True,text=True,timeout=20)
 if p.returncode: return None
 return p.stdout
def envparse(text):
 result={}
 for line in text.splitlines():
  m=re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$',line)
  if m:result[m[1]]=m[2].strip().strip('\"\x27')
 return result
def inventory(env):
 names=sorted(k for k in env if re.search(r'SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|CLIENT_ID|MONGODB|SMTP|CLOUDFLARE|BACKUP|AWS_|S3_|AZURE|ENCRYPT|ZOHO',k,re.I))
 return {k:('nonempty' if env[k] else 'empty') for k in names}
print('UTC',datetime.datetime.now(datetime.timezone.utc).isoformat())
path=pathlib.Path('/opt/apps/moneda/calculator/.env');env=envparse(path.read_text())
print('app_env_credential_name_inventory',json.dumps(inventory(env),sort_keys=True))
print('app_env_key_names',json.dumps(sorted(env)))
print('signing_secret_uses_known_development_default', (env.get('SECRET_KEY') or env.get('FLASK_SECRET_KEY') or 'development-only-change-me')=='development-only-change-me')
print('integration_encryption_dedicated_key_present',bool(env.get('INTEGRATION_ENCRYPTION_KEY')))
uri=env.get('MONGODB_URI','')
try:
 u=urllib.parse.urlsplit(uri);host=(u.hostname or '').lower()
 print('mongodb_uri_shape',json.dumps(dict(scheme=u.scheme,username_present=bool(u.username),password_present=bool(u.password),destination='local-compose' if host in ('mongo','localhost','127.0.0.1') else 'remote-or-other',database_path_present=bool(u.path.strip('/')),query_option_names=sorted(urllib.parse.parse_qs(u.query)))))
except Exception:print('mongodb_uri_shape','unparsed; values suppressed')
print('safe_proxy_flags',json.dumps({k:env.get(k) for k in ('TRUSTED_PROXY_IPS','TRUSTED_PROXY_HOPS','TRUSTED_PROXY_PROTO_HOPS','LOCAL_HTTP_LOGIN_ENABLED','ENVIRONMENT','DEMO_MODE','ZOHO_WORKDRIVE_ENABLED') if k in env}))
ids=(run(['docker','ps','-aq']) or '').split()
containers=json.loads(run(['docker','inspect']+ids) or '[]') if ids else []
for c in containers:
 h=c['HostConfig'];e={x.split('=',1)[0]:x.split('=',1)[1] if '=' in x else '' for x in c['Config'].get('Env',[])}
 print('container',json.dumps(dict(name=c['Name'],image_id=c['Image'],configured_image=c['Config']['Image'],user=c['Config'].get('User'),privileged=h.get('Privileged'),pid=h.get('PidMode'),network=h.get('NetworkMode'),ipc=h.get('IpcMode'),userns=h.get('UsernsMode'),cap_add=h.get('CapAdd'),cap_drop=h.get('CapDrop'),devices=h.get('Devices'),readonly_rootfs=h.get('ReadonlyRootfs'),security_opt=h.get('SecurityOpt'),apparmor=c.get('AppArmorProfile'),mounts=c.get('Mounts'),env_credential_names=inventory(e))))
 if c['Name']=='/calculator-mongo-1':
  args=c['Config'].get('Cmd',[])+c['Config'].get('Entrypoint',[])
  print('mongo_container_auth_flags',json.dumps(dict(auth_flag_present='--auth' in args,noauth_flag_present='--noauth' in args,config_flag_present=any(x in args for x in ('--config','-f')),root_username_env_present=bool(e.get('MONGO_INITDB_ROOT_USERNAME')),root_password_env_present=bool(e.get('MONGO_INITDB_ROOT_PASSWORD')))))
 for target in ('calculator-mongo-1','calculator-backend-1'):
  if c['Name']=='/'+target:
   p=subprocess.run(['docker','logs','--since','2026-11-27T11:45:00Z','--tail','2000',target],capture_output=True,text=True,timeout=15)
   text=p.stdout+'\n'+p.stderr
   patterns={'auth_success':r'Authentication succeeded|Successfully authenticated','auth_failure':r'Authentication failed|Unauthorized','access_control_disabled_warning':r'Access control is not enabled','client_ip_diagnostic':r'client_ip_diagnostic','transport_diagnostic':r'auth_transport_diagnostic','error_terms':r'\bERROR\b|\bCRITICAL\b|Traceback'}
   print('bounded_log_counts',json.dumps(dict(container=target,raw_logs_saved=False,lines_scanned=len(text.splitlines()),exit_code=p.returncode,counts={k:len(re.findall(v,text,re.I)) for k,v in patterns.items()})))
print('env_candidate_files_metadata')
for p in pathlib.Path('/opt/apps/moneda/calculator').glob('.env*'):
 st=p.stat();print(json.dumps(dict(path=str(p),mode=oct(stat.S_IMODE(st.st_mode)),uid=st.st_uid,gid=st.st_gid,size=st.st_size,mtime_utc=datetime.datetime.fromtimestamp(st.st_mtime,datetime.timezone.utc).isoformat())))
daemon=pathlib.Path('/etc/docker/daemon.json')
try:
 d=json.loads(daemon.read_text());print('daemon_json',json.dumps({k:d[k] for k in ('hosts','tls','tlsverify','authorization-plugins','userns-remap','no-new-privileges','icc','live-restore','log-driver','iptables','ip6tables','firewall-backend','userland-proxy','rootless') if k in d}));print('daemon_key_names',sorted(d))
except Exception as exc:print('daemon_json_unavailable',type(exc).__name__)
for target in ('/home/athul/.docker/config.json','/home/athul/.git-credentials'):
 p=pathlib.Path(target)
 try:
  st=p.stat();print('credential_store_file',json.dumps(dict(path=target,mode=oct(stat.S_IMODE(st.st_mode)),size=st.st_size)))
  if p.name=='config.json':
   data=json.loads(p.read_text());print('docker_credential_store_shape',json.dumps(dict(auth_entry_count=len(data.get('auths',{})),credsStore_present=bool(data.get('credsStore')),credHelpers_count=len(data.get('credHelpers',{})))))
 except FileNotFoundError:print('credential_store_file_absent',target)
 except Exception as exc:print('credential_store_file_unavailable',target,type(exc).__name__)
''',python=True)
    collect('host-access-refresh',r'''
date -u --iso-8601=ns
id
getent passwd | awk -F: '{print $1 ":" $3 ":" $4 ":" $6 ":" $7}'
getent group docker sudo adm systemd-journal
stat /var/run/docker.sock /run/containerd/containerd.sock /etc/docker/daemon.json /home/athul/.ssh/authorized_keys
getfacl -cp /var/run/docker.sock /home/athul/.ssh/authorized_keys
ssh-keygen -lf /home/athul/.ssh/authorized_keys | awk '{print $1,$2,$NF}'
find /home/athul/.ssh -maxdepth 1 -type f -printf '%m %u:%g %TY-%Tm-%TdT%TH:%TM:%TS %p\n'
loginctl list-sessions --no-pager
systemctl show docker.service docker.socket -p Id -p FragmentPath -p DropInPaths -p ActiveState -p Listen
ss -lntup
ss -tnp state established
find /etc/nginx /etc/systemd/system /etc/cron.d /etc/ssh /usr/local/sbin -maxdepth 3 -type f -newermt '2026-11-27 11:45:00 UTC' -printf '%TY-%Tm-%TdT%TH:%TM:%TS %u:%g %m %p\n'
find /opt/apps/moneda -maxdepth 3 -type f \( -iname '*backup*' -o -iname '*.dump' -o -iname '*.archive' -o -iname '*mongodump*' \) -printf '%TY-%Tm-%TdT%TH:%TM:%TS %u:%g %m %p\n'
systemctl is-active nginx docker apparmor auditd
cat /sys/module/apparmor/parameters/enabled
cd /opt/apps/moneda/calculator
GIT_OPTIONAL_LOCKS=0 git status --short
git rev-parse HEAD
sha256sum deploy.sh docker-compose.yml .github/workflows/deploy.yml docker/nginx.conf
sha256sum /etc/nginx/sites-available/calculator.monedatechnologies.com*
curl --max-time 10 -sS -o /dev/null -w 'public_https http=%{http_code} tls_verify=%{ssl_verify_result}\n' https://calculator.monedatechnologies.com/
''')
