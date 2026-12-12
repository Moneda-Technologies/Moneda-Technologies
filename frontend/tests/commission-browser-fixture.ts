// Synthetic contracts only. This page never starts authentication or a backend.
import '../src/styles/main.css';
import { appStore } from '../src/state/store';
import { commissionWorkspace } from '../src/pages/commission-workspace';
const w = window as any;
w.requests = []; w.failPosts = false; w.failReports = false; w.testRole = 'superadmin';
const entry = {accrual_entry_id:'synthetic-accrual',recipient_id:'employee-test',recipient_name:'Synthetic Employee',recipient_category:'EMPLOYEE_COMMISSION',currency:'EUR',state:'ELIGIBLE_FOR_SETTLEMENT',reasons:[],accrued_decimal:'3.00',eligible_decimal:'3.00',pending_decimal:'0',settled_decimal:'0',reversed_decimal:'0',recovery_decimal:'0',available_decimal:'3.00',base_decimal:'100.00',rate_decimal:'3',order_id:'synthetic-oc',order_number:'MONEDA-ORDER-CONFIRMATION-2026-VERY-LONG-REFERENCE-000001',customer_name:'Synthetic Customer With A Long Company Name For Responsive Layout Verification',product_name:'Blanket product line',publication_id:'synthetic-publication',calculated_at:'2026-10-01T00:00:00Z',created_at:'2026-10-01T00:00:00Z',created_by:'Synthetic Superadmin',can_approve:true,can_reverse:true};
const customer={...entry,accrual_entry_id:'customer-accrual',recipient_id:'customer-bearer:test',recipient_name:'Synthetic Bearer',recipient_category:'CUSTOMER_INCENTIVE',state:'ACCRUED',reasons:['CUSTOMER_BENEFICIARY_UNVERIFIED','CUSTOMER_ELIGIBILITY_POLICY_UNAPPROVED'],accrued_decimal:'4.00',eligible_decimal:'0',available_decimal:'0',can_approve:false};
const settlement={_id:'synthetic-settlement',recipient_name:'Synthetic Employee',recipient_id:'employee-test',recipient_category:'EMPLOYEE_COMMISSION',currency:'EUR',amount_decimal:'2.00',status:'PENDING_SETTLEMENT',approved_by:'Synthetic Superadmin',approver_name:'Synthetic Superadmin',approved_at:'2026-12-01T00:00:00Z',allocations:[{accrual_entry_id:entry.accrual_entry_id,amount_decimal:'2.00'}],can_record:true,can_cancel:true};
function report(url:URL) {
  const sup=w.testRole==='superadmin';
  let entries=[{...entry,available_decimal:w.changedFacts?'1.00':entry.available_decimal,can_approve:sup,can_reverse:sup},...(sup?[customer]:[])];
  for(const key of ['accrual_entry_id','recipient_category','currency'])if(url.searchParams.get(key)) entries=entries.filter(e=>e[key as keyof typeof e]===url.searchParams.get(key));
  if(url.searchParams.get('search')==='empty')entries=[];
  return {entries,total:entries.length,page:1,limit:25,totals:entries.map(e=>({...e})),accounts:entries,settlements:[{...settlement,can_record:sup}],settlement_total:1,historical_records:[{_id:'legacy',order_id:'historic-oc',status:'ACTIVE',explanation:'Exact recipient balance is unverified.'}],historical_total:1,movements:[],reversals:[],balance_token:sup?'synthetic-balance-token':null,review_required:false,generated_at:'2026-12-01T08:00:00Z',can_manage_rules:sup,can_settle:sup};
}
window.fetch = async (input,init) => {
  const url=new URL(String(input),location.origin); const method=init?.method||'GET';
  w.requests.push({path:url.pathname,method,body:init?.body?JSON.parse(String(init.body)):null});
  if(method==='GET'&&w.failReports&&url.pathname.includes('/balances'))return new Response(JSON.stringify({success:false,message:'Synthetic report unavailable'}),{status:503,headers:{'Content-Type':'application/json'}});
  if(method!=='GET'&&w.failPosts)return new Response(JSON.stringify({success:false,message:'Synthetic stale transaction rejected'}),{status:409,headers:{'Content-Type':'application/json'}});
  let data:any=report(url);
  if(url.pathname.includes('incentive-configurator'))data={customer_types:['WHOLESALER'],product_types:[{id:'blankets',name:'Blankets'}],users:[{_id:'employee-test',name:'Synthetic Employee',manager:{name:'Synthetic Manager'},configurations:[{customer_type:'WHOLESALER',product_type_id:'blankets',product_type_name:'Blankets',user_rate:3,manager_team_rate:1}]}],managers:[],rule_groups:[],maximum_rules:[],individual_configurations:[]};
  else if(url.pathname.endsWith('/synthetic-settlement'))data={...settlement,state_token:'synthetic-state-token'};
  else if(url.pathname.endsWith('/authorize-action'))data={authorization_token:'synthetic-action-token',facts:{settlement_id:'synthetic-settlement',recipient_id:'employee-test',beneficiary_reference:'employee-test',currency:'EUR',amount_decimal:url.pathname.endsWith('/authorize-action')?JSON.parse(String(init?.body)).request.amount_decimal||'2.00':'2.00',status:'PENDING_SETTLEMENT'}};
  else if(method!=='GET')data={...settlement,status:url.pathname.includes('record-payment')?'SETTLED':'PENDING_SETTLEMENT'};
  return new Response(JSON.stringify({success:true,data}),{headers:{'Content-Type':'application/json'}});
};
w.showCommission=async (view:string,role='superadmin')=>{
  w.testRole=role;
  appStore.set({user:{_id:'synthetic-superadmin',role_id:role,permissions:role==='superadmin'?['incentives.view','incentives.manage']:['incentives.view']} as any});
  document.querySelector('#main-content')!.replaceChildren(await commissionWorkspace(view as any));
  return true;
};
await w.showCommission('overview'); w.fixtureReady=true;
