(() => {
 const $=id=>document.getElementById(id);
 const number=n=>Number(n||0).toLocaleString();
 const money=n=>new Intl.NumberFormat("en-ET",{style:"currency",currency:"ETB",maximumFractionDigits:2}).format(Number(n||0)/100);
 $("todayLabel").textContent=new Intl.DateTimeFormat("en-ET",{dateStyle:"full"}).format(new Date());
 function esc(s){return String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
 async function load(){
   $("loadError").hidden=true;
   $("refreshButton").disabled=true;
   try{
     const [meRes,summaryRes]=await Promise.all([
       fetch("/api/admin/me",{credentials:"same-origin"}),
       fetch("/api/admin/overview",{credentials:"same-origin"})
     ]);
     if(meRes.status===401||summaryRes.status===401){location.replace("/admin/login.html");return;}
     if(!meRes.ok||!summaryRes.ok)throw new Error("Could not load dashboard information. Please refresh.");
     const me=await meRes.json(), data=await summaryRes.json();
     const staff=me.staff||{};
     const full=[staff.first_name,staff.last_name].filter(Boolean).join(" ")||staff.username||"Administrator";
     $("staffName").textContent=full;
     $("firstName").textContent=staff.first_name||staff.username||"Administrator";
     $("productsValue").textContent=number(data.products);
     $("ordersValue").textContent=number(data.orders);
     $("customersValue").textContent=number(data.customers);
     $("stockValue").textContent=number(data.low_stock_products);
     $("categoriesValue").textContent=number(data.categories);
     $("salesValue").textContent=data.sales_total_minor_units===null?"Not available":money(data.sales_total_minor_units);
     $("salesNote").textContent=data.sales_note||"Sales totals are not the same as verified payments.";

     // Financial overview is loaded separately so payment permissions
     // cannot prevent the main dashboard from loading.
     try{
       const [paymentsRes,outstandingRes]=await Promise.all([
         fetch("/api/admin/payments",{credentials:"same-origin"}),
         fetch("/api/admin/payments/outstanding",{credentials:"same-origin"})
       ]);
       if(!paymentsRes.ok||!outstandingRes.ok){
         throw new Error("Financial information is unavailable for this account.");
       }
       const paymentsData=await paymentsRes.json();
       const outstandingData=await outstandingRes.json();
       const paymentItems=paymentsData.items||[];
       const outstandingItems=outstandingData.items||[];
       const verified=paymentItems.filter(p=>p.payment_status==="verified").reduce((sum,p)=>sum+Number(p.amount||0),0);
       const pending=paymentItems.filter(p=>p.payment_status==="pending").reduce((sum,p)=>sum+Number(p.amount||0),0);
       const outstanding=outstandingItems.reduce((sum,o)=>sum+Number(o.outstanding_minor_units||0),0);
       $("financialVerified").textContent=money(verified);
       $("financialPending").textContent=money(pending);
       $("financialOutstanding").textContent=money(outstanding);
       $("financialUnpaidCount").textContent=number(outstandingItems.length);
       $("financialNote").textContent="Outstanding balances include orders with no payment records. Only verified payments count as received.";

       const alerts=[];
       outstandingItems.forEach(o=>{
         const balance=Number(o.outstanding_minor_units||0);
         const verifiedAmount=Number(o.verified_total||0);
         const customer=esc(o.customer_name_snapshot||"Customer");
         const reference=esc(o.order_reference||"Unknown order");
         if(o.order_status==="completed"&&balance>0){
           alerts.push({label:"Completed order unpaid",detail:reference+" - "+customer,amount:money(balance),type:"warning"});
         }
         if(verifiedAmount>0&&balance>0){
           alerts.push({label:"Partially paid order",detail:reference+" - "+customer,amount:money(balance),type:"info"});
         }
       });

       paymentItems.filter(p=>p.payment_status==="pending").forEach(p=>{
         alerts.push({
           label:"Payment awaiting verification",
           detail:esc(p.order_reference||"Unknown order")+" - "+esc(p.customer_name_snapshot||"Customer"),
           amount:money(p.amount),
           type:"warning"
         });
       });

       $("paymentOrderAlerts").innerHTML=alerts.length
         ?alerts.map(a=>`<div class="status-row"><div><strong>${a.label}</strong><div class="muted">${a.detail}</div></div><strong>${a.amount}</strong></div>`).join("")
         :'<p class="muted">No payment or order alerts. Everything is up to date.</p>';

     }catch(financialError){
       $("financialNote").textContent=financialError.message||"Financial information could not be loaded.";
     }

     const statuses=data.order_status||{}, entries=Object.entries(statuses);
     $("orderStatuses").innerHTML=entries.length?entries.map(([key,val])=>`<div class="status-row"><span>${esc(key.replaceAll("_"," "))}</span><strong>${number(val)}</strong></div>`).join(""):'<p class="muted">No orders have been recorded yet.</p>';
   }catch(e){$("loadError").textContent=e.message||"Dashboard data could not be loaded.";$("loadError").hidden=false;}
   finally{$("refreshButton").disabled=false;}
 }
 $("refreshButton").addEventListener("click",load);
 $("mobileMenu").addEventListener("click",()=>$("sidebar").classList.toggle("sidebar-open"));
 $("logoutButton").addEventListener("click",async()=>{try{await fetch("/api/admin/logout",{method:"POST",credentials:"same-origin"});}finally{location.replace("/admin/login.html");}});
 load();
})();