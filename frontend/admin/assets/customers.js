(()=>{
const $=id=>document.getElementById(id);
let rows=[];
let selectedId=null;
let detail=null;

const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const money=n=>(Number(n||0)/100).toLocaleString("en-ET",{style:"currency",currency:"ETB"});
const date=s=>s?new Date(s).toLocaleString():"—";

async function req(url,opts={}){
 const r=await fetch(url,{credentials:"same-origin",...opts,headers:{"Content-Type":"application/json",...(opts.headers||{})}});
 let d={};try{d=await r.json()}catch{}
 if(r.status===401){location.replace("/admin/login.html");throw Error("Please sign in again.")}
 if(!r.ok)throw Error(d.error||"Request failed.");
 return d;
}
function notice(m){$("notice").textContent=m;$("notice").hidden=!m;}
function selected(){return rows.find(x=>Number(x.customer_id)===Number(selectedId));}

function renderRows(){
 const q=$("searchCustomers").value.trim().toLowerCase();
 const list=rows.filter(c=>[c.first_name,c.last_name,c.phone,c.email].some(v=>String(v||"").toLowerCase().includes(q)));
 $("customerCount").textContent=`${rows.length} customer${rows.length===1?"":"s"}`;
 $("customerRows").innerHTML=list.map(c=>`
 <button type="button" class="customer-item ${Number(c.customer_id)===Number(selectedId)?"active":""}" data-customer="${c.customer_id}">
 <strong>${esc([c.first_name,c.last_name].filter(Boolean).join(" "))}</strong>
 <small>${esc(c.phone)} · ${Number(c.order_count||0)} order(s)</small>
 </button>`).join("")||'<div class="customer-empty">No matching customers.</div>';
}

function fillProfile(c){
 $("detailTitle").textContent=[c.first_name,c.last_name].filter(Boolean).join(" ");
 $("detailSubtitle").textContent=`Customer #${c.customer_id} · Created ${date(c.created_at)}`;
 $("statusBadge").innerHTML=`<span class="customer-status ${c.customer_status==="inactive"?"inactive":""}">${esc(c.customer_status)}</span>`;
 $("profileSummary").innerHTML=`
 <span>${Number(detail.orders?.length||0)} orders in history</span>
 <span>${detail.addresses?.length||0} saved address(es)</span>
 <span>${detail.notes?.length||0} staff note(s)</span>`;
 $("firstName").value=c.first_name||"";
 $("lastName").value=c.last_name||"";
 $("phone").value=c.phone||"";
 $("email").value=c.email||"";
 $("language").value=c.preferred_language||"en";
 $("customerStatus").value=c.customer_status||"active";
 ["saveCustomer","saveAddress","saveNote"].forEach(id=>$(id).disabled=false);
}

function renderAddresses(){
 const list=detail.addresses||[];
 $("addressList").innerHTML=list.map(a=>`
 <div class="customer-address">
 <strong>${esc(a.address_label||"Address")} ${Number(a.is_default)===1?'<span class="customer-status">Default</span>':""}</strong><br>
 ${esc([a.detailed_location,a.kebele,a.woreda,a.town_city,a.zone,a.region].filter(Boolean).join(", "))}
 </div>`).join("")||'<div class="customer-empty">No addresses saved for this customer.</div>';
}
function renderNotes(){
 const list=detail.notes||[];
 $("noteList").innerHTML=list.map(n=>`
 <div class="customer-note">${esc(n.note_text)}<br><small>${esc(date(n.created_at))} · Staff #${esc(n.staff_id??"—")}</small></div>
 `).join("")||'<div class="customer-empty">No staff notes yet.</div>';
}
function renderOrders(){
 const list=detail.orders||[];
 $("orderRows").innerHTML=list.map(o=>`
 <tr><td><b>${esc(o.order_reference||("Order #"+o.order_id))}</b></td>
 <td>${esc(o.order_status)}</td><td>${esc(o.fulfilment_method||"—")}</td>
 <td>${money(o.grand_total)}</td><td>${esc(date(o.created_at))}</td></tr>
 `).join("")||'<tr><td colspan="5">No orders found.</td></tr>';
}
async function loadDetail(id){
 selectedId=Number(id);
 renderRows();
 try{
  detail=await req(`/api/admin/customers/${selectedId}`);
  fillProfile(detail.customer);
  renderAddresses();renderNotes();renderOrders();
 }catch(e){notice(e.message);}
}
async function load(){
 notice("");
 try{
  const d=await req("/api/admin/customers");
  rows=d.items||[];
  if(selectedId&&!rows.some(c=>Number(c.customer_id)===Number(selectedId)))selectedId=null;
  renderRows();
  if(selectedId)await loadDetail(selectedId);
  else if(rows.length)await loadDetail(rows[0].customer_id);
  else{
   detail=null;
   $("customerCount").textContent="0 customers";
   $("detailTitle").textContent="No customers found";
   $("detailSubtitle").textContent="Customer profiles will appear here.";
   $("customerRows").innerHTML='<div class="customer-empty">No customers found.</div>';
  }
 }catch(e){notice(e.message);}
}

$("customerRows").addEventListener("click",e=>{
 const b=e.target.closest("[data-customer]");
 if(b)loadDetail(b.dataset.customer);
});
$("searchCustomers").addEventListener("input",renderRows);
$("refreshButton").onclick=load;
$("mobileMenu").onclick=()=>$("sidebar").classList.toggle("sidebar-open");

$("customerForm").addEventListener("submit",async e=>{
 e.preventDefault();if(!selectedId)return;
 try{
  await req(`/api/admin/customers/${selectedId}`,{method:"PUT",body:JSON.stringify({
   first_name:$("firstName").value,
   last_name:$("lastName").value,
   phone:$("phone").value,
   email:$("email").value||null,
   preferred_language:$("language").value,
   customer_status:$("customerStatus").value
  })});
  await load();
  notice("Customer profile updated successfully.");
 }catch(e){notice(e.message);}
});

$("addressForm").addEventListener("submit",async e=>{
 e.preventDefault();if(!selectedId)return;
 try{
  await req(`/api/admin/customers/${selectedId}/addresses`,{method:"POST",body:JSON.stringify({
   address_label:$("addressLabel").value,
   region:$("region").value,
   zone:$("zone").value,
   town_city:$("townCity").value,
   woreda:$("woreda").value,
   kebele:$("kebele").value,
   detailed_location:$("detailedLocation").value,
   is_default:$("isDefault").checked
  })});
  $("addressForm").reset();
  await loadDetail(selectedId);
  notice("Customer address added successfully.");
 }catch(e){notice(e.message);}
});

$("noteForm").addEventListener("submit",async e=>{
 e.preventDefault();if(!selectedId)return;
 try{
  await req(`/api/admin/customers/${selectedId}/notes`,{method:"POST",body:JSON.stringify({note_text:$("noteText").value})});
  $("noteForm").reset();
  await loadDetail(selectedId);
  notice("Staff note added successfully.");
 }catch(e){notice(e.message);}
});

$("logoutButton").onclick=async()=>{
 try{await req("/api/admin/logout",{method:"POST"})}
 finally{location.replace("/admin/login.html")}
};

req("/api/admin/me").then(load).catch(()=>location.replace("/admin/login.html"));
})();
