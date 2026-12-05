'use strict';
(function () {
  const $ = (s, root=document) => root.querySelector(s);
  const S = {user:null, csrf:'', demo:false, route:'home', cache:{}, chatId:localStorage.getItem('oc-chat-id')||'', chat:[], busy:false};
  const ROLES = {farmer:'Agriculteur',collection_manager:'Responsable de collecte',team_lead:'Chef d’équipe récolte',logistics_manager:'Responsable logistique',mill_manager:'Responsable du pressoir',admin:'Administrateur'};
  const NAV = {
    visitor:[['home','Accueil'],['map','Carte interactive'],['info','La coopérative'],['register','Adhésion'],['help','Aide']],
    farmer:[['dashboard','Tableau de bord'],['orchards','Mes vergers'],['harvests','Récoltes'],['tracking','Suivi'],['alerts','Alertes'],['map','Carte'],['notifications','Notifications'],['help','Aide']],
    collection_manager:[['dashboard','Tableau de bord'],['harvests','Demandes de récolte'],['alerts','Alertes'],['tours','Tournées'],['calendar','Ressources & calendrier'],['map','Carte'],['xml','Échanges XML'],['notifications','Notifications'],['help','Aide']],
    team_lead:[['dashboard','Tableau de bord'],['tours','Mes tournées'],['tracking','Saisie de récolte'],['map','Carte'],['notifications','Notifications'],['help','Aide']],
    logistics_manager:[['dashboard','Tableau de bord'],['resources','Ressources'],['calendar','Calendrier'],['tours','Tournées'],['notifications','Notifications'],['help','Aide']],
    mill_manager:[['dashboard','Tableau de bord'],['mill','Réceptions du pressoir'],['tours','Tournées'],['notifications','Notifications'],['help','Aide']],
    admin:[['dashboard','Tableau de bord'],['accounts','Comptes & adhésions'],['xml','Échanges XML'],['settings','Paramètres'],['map','Carte'],['notifications','Notifications'],['help','Aide']]
  };
  const esc = v => String(v==null?'':v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const val = (o,k,d='') => o && o[k]!=null ? o[k] : d;
  const today = () => new Date().toISOString().slice(0,10);
  const future = () => {let d=new Date();d.setDate(d.getDate()+1);return d.toISOString().slice(0,10)};
  const frdate = x => x ? new Date(x+'T12:00:00').toLocaleDateString('fr-FR') : '—';
  const num = (x,d=0) => Number(x||d).toLocaleString('fr-FR');
  const statusLabel = {pending_review:'À examiner',approved:'Validée',rejected:'Refusée',scheduled:'Planifiée',in_progress:'En cours',completed:'Terminée',cancelled:'Annulée',new:'Nouvelle',treated:'Traitée',planned:'Planifiée',available:'Disponible',unavailable:'Indisponible',maintenance:'Maintenance',in_transit:'En route',received:'Réceptionnée'};
  const badge = s => '<span class="badge '+esc(s||'')+'">'+esc(statusLabel[s]||s||'—')+'</span>';
  const button = (label, action, cls='btn') => '<button class="'+cls+'" data-action="'+esc(action)+'">'+label+'</button>';
  const input = (label,name,type='text',opts={}) => '<label>'+label+'<input name="'+name+'" type="'+type+'" '+(opts.required?'required ':'')+(opts.min!=null?'min="'+opts.min+'" ':'')+(opts.step?'step="'+opts.step+'" ':'')+(opts.value!=null?'value="'+esc(opts.value)+'" ':'')+(opts.placeholder?'placeholder="'+esc(opts.placeholder)+'" ':'')+'></label>';
  const select = (label,name,items,required=true) => '<label>'+label+'<select name="'+name+'" '+(required?'required':'')+'>'+items.map(x=>'<option value="'+esc(x[0])+'">'+esc(x[1])+'</option>').join('')+'</select></label>';
  const textarea = (label,name,required=true) => '<label class="wide">'+label+'<textarea name="'+name+'" '+(required?'required':'')+'></textarea></label>';
  const form = (title, fields, submit='Enregistrer', extra='') => '<form class="panel-form"><h3>'+title+'</h3><div class="form-grid">'+fields+'</div><div class="form-actions"><button class="btn primary" type="submit">'+submit+'</button>'+extra+'</div></form>';
  const table = (heads, rows) => '<div class="table-wrap"><table><thead><tr>'+heads.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+ (rows.length?rows.join(''):'<tr><td colspan="'+heads.length+'" class="empty">Aucune donnée pour le moment.</td></tr>')+'</tbody></table></div>';
  const tr = cells => '<tr>'+cells.map(c=>'<td>'+c+'</td>').join('')+'</tr>';
  const section = (title,desc,body,action='') => '<div class="page-head"><div><div class="eyebrow">OLIVECONNECT · SFAX</div><h1>'+title+'</h1><p>'+desc+'</p></div>'+action+'</div>'+body;
  const card = (title,value,note,icon='◌') => '<article class="stat-card"><div class="stat-icon">'+icon+'</div><div class="stat-value">'+esc(value)+'</div><div class="stat-title">'+title+'</div><div class="stat-note">'+note+'</div></article>';
  function toast(msg, error=false) { const el=$('#toast'); el.textContent=msg||''; el.className='toast show'+(error?' error':''); clearTimeout(S.toastTimer); S.toastTimer=setTimeout(()=>el.className='toast',5000); }
  async function api(path, method='GET', body) {
    const headers={'Accept':'application/json'};
    if(body!==undefined) headers['Content-Type']='application/json';
    if(method!=='GET' && method!=='HEAD' && S.csrf) headers['X-CSRF-Token']=S.csrf;
    const response=await fetch(path,{method,credentials:'same-origin',headers,body:body===undefined?undefined:JSON.stringify(body)});
    let payload={}; try {payload=await response.json()} catch {}
    if(!response.ok) {const e=new Error(payload.error||('Erreur HTTP '+response.status)); e.status=response.status;e.details=payload.details;throw e}
    return payload;
  }
  const get = p=>api(p);
  const post = (p,b)=>api(p,'POST',b);
  const patch = (p,b)=>api(p,'PATCH',b);
  const put = (p,b)=>api(p,'PUT',b);
  function notifyError(e) {
    if(e.status===429 || /quota|limite|trop de requêtes/i.test(e.message)) toast('Limite atteinte. Réessayez un peu plus tard.',true);
    else toast(e.message||'Une erreur est survenue.',true);
  }
  function go(route) {
    S.route=route; history.pushState({route},'', '#'+route); render();
  }
  function renderNav() {
    const role=S.user?S.user.role:'visitor', links=NAV[role]||NAV.visitor;
    $('#sidebar').innerHTML='<div class="brand"><span class="brand-mark">O</span><span>Olive<span class="brand-light">Connect</span><small>COOPÉRATIVE DE SFAX</small></span></div><nav>'+links.map(x=>'<button class="nav-item '+(S.route===x[0]?'active':'')+'" data-route="'+x[0]+'"><span class="nav-dot"></span>'+x[1]+'</button>').join('')+'</nav><div class="sidebar-bottom"><div class="season-chip">● <span>Saison de récolte</span></div><div class="profile-mini"><div class="avatar">'+esc((S.user?.name||'V').slice(0,1).toUpperCase())+'</div><div><b>'+esc(S.user?.name||'Visiteur')+'</b><small>'+esc(S.user?ROLES[role]:'Accès public')+'</small></div></div></div>';
    $('#topbar').innerHTML='<button class="mobile-menu" data-action="menu" aria-label="Ouvrir le menu">☰</button><div class="topbar-title">'+esc((links.find(x=>x[0]===S.route)||['','OliveConnect'])[1])+'</div><div class="topbar-right"><span class="top-date">'+new Date().toLocaleDateString('fr-FR',{weekday:'long',day:'numeric',month:'long'})+'</span>'+(S.demo?'<span class="top-date">Mode démo local</span>':(S.user?'<button class="avatar top-avatar" data-action="logout" title="Déconnexion">'+esc(S.user.name.slice(0,1).toUpperCase())+'</button>':'<button class="btn small" data-route="login">Connexion</button>'))+'</div>';
  }
  async function refreshSession(){const x=await get('/api/session');S.user=x.user;S.csrf=x.csrf||'';S.demo=Boolean(x.demo)}
  function loadData(path,key=S.route) {return get(path).then(x=>{S.cache[key]=x;return x})}
  async function render() {
    renderNav();
    const root=$('#app'); root.innerHTML='<div class="loading"><span></span>Chargement de l’espace…</div>';
    try {
      const view=VIEWS[S.route]||VIEWS.home;
      root.innerHTML=await view();
      if(S.route==='map') setTimeout(initMap,50);
      if(S.route==='help') bindChat();
    } catch(e) {root.innerHTML='<div class="error-panel"><h2>Cette page n’a pas pu charger</h2><p>'+esc(e.message)+'</p><button class="btn" data-action="reload">Réessayer</button></div>'}
  }
  window.addEventListener('popstate',()=>{S.route=location.hash.slice(1)||'home';render()});
  document.addEventListener('click',async e=>{
    const route=e.target.closest('[data-route]'); if(route){e.preventDefault();go(route.dataset.route);return}
    const btn=e.target.closest('[data-action]');if(!btn)return;
    const act=btn.dataset.action;
    if(act==='menu'){$('#sidebar').classList.toggle('open');return}
    if(act==='logout'){try{await post('/api/auth/logout',{});S.user=null;S.csrf='';S.route='home';toast('Vous êtes déconnecté.');render()}catch(err){notifyError(err)}return}
    if(act==='reload'){render();return}
    if(act==='approve' || act==='reject'){reviewRequest(btn);return}
    if(act==='decision'){harvestDecision(btn);return}
    if(act==='maturity-check'){maturityCheck(btn);return}
    if(act==='alert-state'){alertState(btn);return}
    if(act==='orchard-status'){orchardStatus(btn);return}
    if(act==='tour-progress'){tourProgress(btn);return}
    if(act==='cancel-harvest'){cancelHarvest(btn);return}
    if(act==='read-notification'){markRead(btn);return}
    if(act==='receive'){receiveDelivery(btn);return}
    if(act==='xml-export'){exportXml();return}
    if(act==='chat-send'){sendChat();return}
    if(act==='chat-clear'){S.chat=[];S.chatId='';localStorage.removeItem('oc-chat-id');render();return}
  });
  document.addEventListener('change',e=>{
    if(e.target.name==='kind' && S.route==='xml'){const op=e.target.form?.querySelector('[name=xml_operation]');if(!op)return;const allowed=['references','weather','maturity','capacity'].includes(e.target.value);const option=op.querySelector('option[value=import]');if(option)option.disabled=!allowed;if(!allowed&&op.value==='import')op.value='validate'}
  });
  document.addEventListener('submit',async e=>{
    const f=e.target.closest('form');if(!f)return;e.preventDefault();
    try {await submitForm(f)} catch(err){notifyError(err)}
  });
  function formData(f) {const o={};new FormData(f).forEach((v,k)=>{if(o[k]!==undefined){if(!Array.isArray(o[k]))o[k]=[o[k]];o[k].push(v)}else o[k]=v});return o}
  function finish(msg,route=S.route) {toast(msg);S.cache={};S.route=route;render()}


  async function homeView() {
    if(S.user) return '<div class="hero compact"><div class="hero-copy"><div class="eyebrow">LA COOPÉRATIVE, CONNECTÉE</div><h1>Bienvenue, '+esc(S.user.name.split(' ')[0])+'.</h1><p>Les récoltes, les ressources et les équipes au même endroit.</p><button class="btn primary" data-route="dashboard">Ouvrir mon espace <span>→</span></button></div><div class="hero-art"><div class="sun"></div><div class="olive-tree tree-a">♣</div><div class="olive-tree tree-b">♣</div><div class="hill h1"></div><div class="hill h2"></div></div></div><div class="feature-grid"><article class="feature"><b>01 · VERGERS</b><h3>Un suivi clair</h3><p>Parcelles, maturité et opérations de récolte réunies.</p></article><article class="feature"><b>02 · ÉQUIPES</b><h3>Une collecte coordonnée</h3><p>Demandes, tournées et ressources planifiées ensemble.</p></article><article class="feature"><b>03 · COOPÉRATIVE</b><h3>Des alertes partagées</h3><p>Restez informé des aléas de terrain et de réception.</p></article></div>';
    return '<div class="hero"><div class="hero-copy"><div class="eyebrow">LA COOPÉRATIVE OLÉICOLE DE SFAX</div><h1>La récolte<br><em>en harmonie.</em></h1><p>Une saison plus simple à organiser. Gérez vos vergers, coordonnez la collecte et gardez chaque équipe au courant.</p><div class="hero-actions"><button class="btn primary" data-route="register">Rejoindre la coopérative <span>→</span></button><button class="btn ghost" data-route="info">Découvrir OliveConnect</button></div><div class="hero-proof"><span>✳</span> Des vergers aux pressoirs, un même fil de saison.</div></div><div class="hero-art"><div class="sun"></div><div class="art-label">S F A X <span>·</span> T U N I S I E</div><div class="olive-tree tree-a">♣</div><div class="olive-tree tree-b">♣</div><div class="olive-tree tree-c">♣</div><div class="hill h1"></div><div class="hill h2"></div><div class="art-note"><b>Une saison, ensemble.</b><small>La coopérative au rythme de l’olivier.</small></div></div></div><div class="feature-grid"><article class="feature"><b>01 · VERGERS</b><h3>Tout commence au champ</h3><p>Gardez une vue simple sur les parcelles, leur maturité et les besoins signalés.</p><button class="text-link" data-route="map">Voir la carte →</button></article><article class="feature"><b>02 · COLLECTE</b><h3>Chaque équipe à sa place</h3><p>Les demandes validées deviennent des tournées avec ressources affectées.</p><button class="text-link" data-route="info">En savoir plus →</button></article><article class="feature"><b>03 · COOPÉRATIVE</b><h3>Un suivi partagé</h3><p>Alertes, notifications et réceptions accompagnent la saison jusqu’au pressoir.</p><button class="text-link" data-route="help">Consulter l’aide →</button></article></div>';
  }
  async function loginView() {
    return section('Connexion','Accédez à votre espace sécurisé.','<div class="auth-wrap"><div class="auth-intro"><div class="eyebrow">VOTRE ESPACE</div><h2>La saison<br>continue ici.</h2><p>Connectez-vous pour retrouver vos vergers, vos équipes et vos notifications.</p></div>'+form('Se connecter',input('Adresse e-mail','email','email',{required:true})+input('Mot de passe','password','password',{required:true}),'Connexion')+'<p class="muted">Vous êtes agriculteur ? <button class="text-link" data-route="register">Demandez votre adhésion</button></p></div>');
  }
  async function registerView() {
    return section('Demande d’adhésion','Proposez votre candidature à la coopérative de Sfax.','<div class="auth-wrap">'+form('Vos coordonnées',input('Nom complet','name','text',{required:true})+input('Adresse e-mail','email','email',{required:true})+input('Téléphone','phone','tel')+textarea('Présentez brièvement votre exploitation','orchard_summary'),'Envoyer la demande')+'<p class="muted">L’accès agriculteur est activé après examen par un administrateur.</p></div>');
  }
  async function infoView() {
    const d=await get('/api/public/info');
    return section('La coopérative','Un outil commun pour organiser la saison oléicole.','<div class="info-layout"><article class="panel"><div class="eyebrow">NOTRE RÉGION</div><h2>'+esc(d.region)+' · Tunisie</h2><p>'+esc(d.description)+'</p><p>OliveConnect accompagne les agriculteurs, les responsables de collecte, les équipes de récolte, la logistique et le pressoir au fil des opérations.</p><button class="btn primary" data-route="register">Demander à rejoindre →</button></article><div class="info-cards"><article class="feature"><b>01 · GÉRER</b><h3>Vergers & alertes</h3><p>Les agriculteurs tiennent leurs fiches à jour et signalent les aléas.</p></article><article class="feature"><b>02 · PLANIFIER</b><h3>Demandes & tournées</h3><p>Les demandes sont vérifiées avant la planification des équipes.</p></article><article class="feature"><b>03 · SUIVRE</b><h3>Ressources & réception</h3><p>La collecte transmet les bennes et quantités jusqu’au pressoir.</p></article></div></div>');
  }
  async function dashboardView() {
    const d=await get('/api/dashboard'), n=d.unread_notifications||0;
    const base='<div class="stats-grid">'+card('Vergers suivis',num(d.orchards),'dans votre périmètre','♧')+card('Demandes de récolte',num(d.open_harvests),'à chaque étape','↗')+card('Alertes ouvertes',num(d.open_alerts),'à surveiller','!')+card('Notifications',num(n),'messages récents','◉')+'</div>';
    const detail='<div class="dashboard-grid"><article class="panel"><div class="panel-head"><div><div class="eyebrow">VOTRE ESPACE</div><h2>Aller à l’essentiel</h2></div></div><div class="quick-links">'+(S.user.role==='farmer'?'<button data-route="orchards">♧ <span>Gérer mes vergers</span> →</button><button data-route="harvests">↗ <span>Déclarer une récolte</span> →</button><button data-route="alerts">! <span>Signaler un problème</span> →</button>':S.user.role==='collection_manager'?'<button data-route="harvests">↗ <span>Examiner les demandes</span> →</button><button data-route="tours">◷ <span>Planifier une tournée</span> →</button><button data-route="alerts">! <span>Traiter les alertes</span> →</button>':S.user.role==='team_lead'?'<button data-route="tours">◷ <span>Mes tournées</span> →</button><button data-route="tracking">＋ <span>Saisir une récolte</span> →</button>':S.user.role==='logistics_manager'?'<button data-route="resources">♙ <span>Gérer les ressources</span> →</button><button data-route="calendar">▦ <span>Calendrier de disponibilité</span> →</button>':S.user.role==='mill_manager'?'<button data-route="mill">◉ <span>Réceptions du pressoir</span> →</button>':'<button data-route="accounts">♙ <span>Gérer les adhésions</span> →</button><button data-route="settings">⚙ <span>Paramètres</span> →</button>')+'</div></article><article class="panel accent-panel"><div class="eyebrow">UN COUP DE MAIN ?</div><h2>Un doute sur la prochaine étape ?</h2><p>L’assistant OliveConnect peut expliquer les parcours et les outils disponibles.</p><button class="btn light" data-route="help">Poser une question →</button></article></div>';
    return section('Tableau de bord','Une vue d’ensemble adaptée à votre rôle dans la coopérative.',base+detail);
  }
  async function orchardsView() {
    const data=await get(S.user?.role==='farmer'?'/api/orchards/mine':'/api/orchards'), rows=data.map(o=>tr(['<b>'+esc(o.name)+'</b><small>'+esc(o.owner_name||'Mon exploitation')+'</small>',esc(o.variety||'—'),num(o.area_ha)+' ha',o.maturity_score==null?'Non mesurée':Math.round(o.maturity_score*100)+'%',badge(o.status),'<button class="text-link" data-action="orchard-status" data-id="'+o.id+'" data-status="'+esc(o.status==='attention'?'available':'attention')+'">Modifier le suivi</button>']));
    const body=S.user?.role==='farmer'?form('Ajouter un verger',input('Nom du verger','name','text',{required:true})+input('Latitude','latitude','number',{required:true,step:'0.000001',value:'34.7406'})+input('Longitude','longitude','number',{required:true,step:'0.000001',value:'10.7603'})+input('Surface (ha)','area_ha','number',{required:true,min:'.01',step:'.01'})+input('Variété principale','variety','text',{required:true})+input('Nombre d’arbres','tree_count','number',{value:'0'})+input('Code de parcelle','plot_code')+'<label class="check-field"><input type="checkbox" name="publicly_visible" value="true"> Montrer sur la carte publique</label>','Créer le verger'):'<div class="notice">La gestion des vergers est réservée aux agriculteurs. Les emplacements publics restent visibles sur la carte.</div>';
    return section('Vergers','Parcelles, surface et état de maturité.', '<div class="panel">'+table(['Verger / agriculteur','Variété','Surface','Maturité','État','Action'],rows)+'</div><div class="content-gap">'+body+'</div>');
  }
  async function harvestsView() {
    const d=await get('/api/harvests'), role=S.user.role, orchards=role==='farmer'?await get('/api/orchards/mine'):[], leads=(role==='collection_manager'||role==='admin')?await get('/api/staff?role=team_lead'):[];
    const rows=d.map(h=>{
      const action=role==='collection_manager'||role==='admin'? (h.status==='pending_review'?'<button class="btn small primary" data-action="decision" data-id="'+h.id+'" data-decision="approved">Valider</button> <button class="btn small danger" data-action="decision" data-id="'+h.id+'" data-decision="rejected">Refuser</button>':'—') : role==='farmer'&&['pending_review','approved','scheduled'].includes(h.status)?'<button class="text-link" data-action="cancel-harvest" data-id="'+h.id+'">Annuler</button>':'—';
      return tr(['#'+h.id+' · '+esc(h.orchard_name),esc(h.farmer_name||''),frdate(h.desired_date),num(h.estimated_kg)+' kg',badge(h.status),action])
    });
    const own=role==='farmer'?form('Déclarer une demande',select('Verger','orchard_id',orchards.map(o=>[o.id,o.name]))+select('Type de récolte','harvest_type',[['planned','Planifiée'],['urgent','Urgente']])+input('Date souhaitée','desired_date','date',{required:true,value:future()})+input('Volume estimé (kg)','estimated_kg','number',{required:true,min:'1',step:'1'}),'Envoyer la demande'):'';
    const schedule=(role==='collection_manager'||role==='admin')?'<div class="content-gap">'+form('Planifier une tournée',input('Identifiants de demandes validées (séparés par des virgules)','harvest_ids_text','text',{required:true,placeholder:'ex. 12, 13'})+input('Date de collecte','scheduled_date','date',{required:true,value:future()})+select('Chef d’équipe','lead_user_id',[['','À affecter'],...leads.map(x=>[x.id,x.name])],false)+input('Notes','notes')+'<label class="check-field"><input type="checkbox" name="maturity_override" value="true"> Confirmer malgré une alerte de maturité</label>','Créer la tournée','<button type="button" class="btn" data-action="maturity-check">Vérifier la maturité</button>')+'</div>':'';
    return section(role==='farmer'?'Mes récoltes':'Demandes de récolte','Les demandes sont suivies de leur examen jusqu’à la collecte.','<div class="panel">'+table(['Demande','Agriculteur','Date souhaitée','Volume','État','Action'],rows)+'</div>'+(own?'<div class="content-gap">'+own+'</div>':'')+schedule);
  }
  async function alertsView() {
    const d=await get('/api/alerts'), role=S.user.role, orchards=role==='farmer'?await get('/api/orchards'):[];
    const rows=d.map(a=>tr(['<b>'+esc(a.alert_type)+'</b><small>'+esc(a.orchard_name)+' · '+frdate(a.created_at?.slice(0,10))+'</small>',esc(a.description),badge(a.status),role==='collection_manager'||role==='admin'?'<button class="btn small" data-action="alert-state" data-id="'+a.id+'" data-status="'+(a.status==='new'?'in_progress':'treated')+'">'+(a.status==='new'?'Prendre en charge':'Clôturer')+'</button>':'—']));
    const add=role==='farmer'?form('Signaler une alerte',select('Verger','orchard_id',orchards.map(o=>[o.id,o.name]))+select('Type','alert_type',[['maladie','Maladie'],['ravageur','Ravageur'],['météo','Météo'],['accès','Accès au verger'],['autre','Autre']])+textarea('Description','description'),'Transmettre le signalement'):'';
    return section('Alertes','Les équipes suivent les incidents signalés dans les vergers.','<div class="panel">'+table(['Signalement','Description','État','Action'],rows)+'</div>'+(add?'<div class="content-gap">'+add+'</div>':''));
  }


  async function toursView() {
    const d=await get('/api/tours'), role=S.user.role, harvests=(role==='collection_manager'||role==='admin')?await get('/api/harvests'):[], resources=(role==='logistics_manager'||role==='collection_manager'||role==='admin')?await get('/api/resources'):[];
    const rows=d.map(t=>tr(['<b>Tournée #'+t.id+'</b><small>'+num(t.harvest_count)+' collecte(s)</small>',frdate(t.scheduled_date),esc(t.lead_name||'À affecter'),badge(t.status),role==='team_lead'&&t.status==='planned'?'<button class="btn small primary" data-action="tour-progress" data-id="'+t.id+'" data-status="in_progress">Démarrer</button>':role==='team_lead'&&t.status==='in_progress'?'<button class="btn small" data-action="tour-progress" data-id="'+t.id+'" data-status="completed">Terminer</button>':'—']));
    let extra='';
    if(role==='collection_manager'||role==='admin'){
      const ready=harvests.filter(h=>h.status==='approved');
      const readyHint=ready.length?'<p class="muted">Demandes validées : '+ready.map(h=>'#'+h.id+' '+esc(h.orchard_name)).join(' · ')+'</p>':'<p class="muted">Aucune demande validée disponible actuellement.</p>';
      extra+=form('Affecter les ressources à une tournée',select('Tournée','tour_id',d.filter(t=>t.status==='planned').map(t=>[t.id,'Tournée #'+t.id+' · '+frdate(t.scheduled_date)]))+'<label class="wide">Ressources à affecter<select name="resource_ids" multiple required size="4">'+resources.map(r=>'<option value="'+r.id+'">'+esc(r.code+' · '+r.name+' ('+statusLabel[r.state]+')')+'</option>').join('')+'</select><small>Maintenez Ctrl pour sélectionner plusieurs ressources.</small></label>','Enregistrer l’affectation')+'<div class="content-gap">'+readyHint+'</div>';
    }
    return section(role==='team_lead'?'Mes tournées':'Planification des tournées','Tournées, dates, chefs d’équipe et moyens affectés.','<div class="panel">'+table(['Tournée','Date','Chef d’équipe','État','Action'],rows)+'</div>'+(extra?'<div class="content-gap">'+extra+'</div>':''));
  }
  async function trackingView() {
    const tours=await get('/api/tours'), harvests=await get('/api/harvests'), resources=S.user.role==='team_lead'?await get('/api/resources'):[];
    const active=tours.filter(t=>t.status==='in_progress'), hs=harvests.filter(h=>h.status==='in_progress'||h.status==='scheduled');
    const fields=select('Tournée en cours','tour_id',active.map(t=>[t.id,'Tournée #'+t.id+' · '+frdate(t.scheduled_date)]))+select('Demande de collecte','harvest_id',hs.map(h=>[h.id,'#'+h.id+' · '+h.orchard_name]))+input('Quantité récoltée (kg)','quantity_kg','number',{required:true,min:'.1',step:'.1'})+select('Benne affectée (facultatif)','bin_id',[['','Aucune'],...resources.filter(r=>r.kind==='bin').map(r=>[r.id,r.code+' · '+r.name])],false);
    const extra=S.user.role==='team_lead'||S.user.role==='admin'?form('Saisir une récolte',fields,'Enregistrer la quantité'):'<div class="notice">Le suivi détaillé est réservé au chef d’équipe affecté à la tournée.</div>';
    const rows=active.map(t=>tr(['Tournée #'+t.id,frdate(t.scheduled_date),esc(t.lead_name||''),badge(t.status)]));
    return section('Suivi de récolte','Avancement des équipes et quantités relevées sur le terrain.','<div class="panel"><div class="panel-head"><div><div class="eyebrow">EN COURS</div><h2>Tournées actives</h2></div></div>'+table(['Tournée','Date','Chef d’équipe','État'],rows)+'</div><div class="content-gap">'+extra+'</div>');
  }
  async function resourcesView() {
    const d=await get('/api/resources'), rows=d.map(r=>tr([esc(r.code),esc(r.name),esc({worker:'Équipe',tractor:'Tracteur',bin:'Benne',equipment:'Matériel'}[r.kind]||r.kind),r.kind==='bin'?num(r.capacity_kg)+' kg':num(r.quantity),badge(r.state),S.user.role==='logistics_manager'||S.user.role==='admin'?'<button class="text-link" data-action="resource-toggle" data-id="'+r.id+'" data-name="'+esc(r.name)+'" data-state="'+(r.state==='available'?'maintenance':'available')+'" data-qty="'+r.quantity+'" data-cap="'+r.capacity_kg+'">Changer l’état</button>':'—']));
    return section('Ressources','Suivez les équipes, véhicules, bennes et équipements disponibles.','<div class="panel">'+table(['Code','Ressource','Type','Capacité / quantité','État','Action'],rows)+'</div>'+(S.user.role==='logistics_manager'||S.user.role==='admin'?'<div class="content-gap">'+form('Ajouter une ressource',select('Type','kind',[['worker','Équipe'],['tractor','Tracteur'],['bin','Benne'],['equipment','Équipement']])+input('Code unique','code','text',{required:true})+input('Nom','name','text',{required:true})+input('Capacité (kg)','capacity_kg','number',{min:'0',step:'1',value:'0'})+input('Quantité','quantity','number',{min:'1',value:'1'})+input('Spécialité','specialty')+input('Plaque du véhicule','plate')+textarea('Notes','notes',false),'Ajouter')+'</div>':''));
  }
  async function calendarView() {
    const d=await get('/api/calendar'), resources=await get('/api/resources');
    const rows=(d.assignments||[]).filter(x=>x.tour_id).map(x=>tr([esc(x.name),esc({worker:'Équipe',tractor:'Tracteur',bin:'Benne',equipment:'Matériel'}[x.kind]||x.kind),'Tournée #'+x.tour_id,frdate(x.scheduled_date),num(x.quantity),badge(x.status)]));
    const blocks=(d.blocks||[]).map(x=>tr([esc(x.resource_name),frdate(x.start_date)+' → '+frdate(x.end_date),esc(x.reason)]));
    const blockForm=S.user.role==='logistics_manager'||S.user.role==='admin'?'<div class="content-gap">'+form('Bloquer une ressource',select('Ressource','resource_id',resources.map(x=>[x.id,x.code+' · '+x.name]))+input('Date de début','start_date','date',{required:true,value:today()})+input('Date de fin','end_date','date',{required:true,value:today()})+input('Motif','reason','text',{required:true}),'Enregistrer le blocage')+'</div>':'';
    return section('Ressources & calendrier','Consultez les affectations et les périodes d’indisponibilité.','<div class="panel"><h2>Affectations</h2>'+table(['Ressource','Type','Tournée','Date','Quantité','État'],rows)+'</div><div class="content-gap panel"><h2>Périodes bloquées</h2>'+table(['Ressource','Période','Motif'],blocks)+'</div>'+blockForm);
  }
  async function millView() {
    const [deliveries,caps]=await Promise.all([get('/api/deliveries'),get('/api/capacities')]);
    const drows=deliveries.map(x=>tr(['Réception #'+x.id+' · Benne '+esc(x.bin_code)+' · '+esc(x.bin_name),'Tournée #'+x.tour_id,frdate(x.scheduled_date),badge(x.status),x.status==='in_transit'?'<button class="btn small primary" data-action="receive" data-id="'+x.id+'">Confirmer la réception</button>':x.status==='received'?num(x.weight_kg)+' kg · '+esc(x.quality||'À peser'):'—']));
    const capsRows=caps.map(x=>tr([esc(x.mill_name),num(x.capacity_kg)+' kg',frdate(x.period_start)+' → '+frdate(x.period_end)]));
    const formWeight=form('Peser une benne réceptionnée',input('ID de réception','id','number',{required:true,min:'1'})+input('Poids net (kg)','weight_kg','number',{required:true,min:'.1',step:'.1'})+input('Qualité','quality','text',{required:true})+input('Notes','notes'),'Enregistrer la pesée');
    const capForm=S.user.role==='mill_manager'||S.user.role==='admin'?'<div class="content-gap">'+form('Capacité de traitement',input('Nom du pressoir','mill_name','text',{required:true})+input('Capacité (kg)','capacity_kg','number',{required:true,min:'0',step:'1'})+input('Du','period_start','date',{required:true,value:today()})+input('Au','period_end','date',{required:true,value:today()}),'Enregistrer la capacité')+'</div>':'';
    return section('Réceptions du pressoir','Confirmez l’arrivée des bennes, saisissez les pesées et consultez les capacités.','<div class="panel">'+table(['Benne','Tournée','Date','État','Réception / pesée'],drows)+'</div><div class="content-gap">'+formWeight+'</div><div class="content-gap panel"><h2>Capacité du pressoir</h2>'+table(['Site','Capacité','Période'],capsRows)+'</div>'+capForm);
  }
  async function mapView() {
    return section('Carte des vergers','Repérez les emplacements publiquement partagés par la coopérative.','<div class="map-legend"><span>●</span> Verger partagé <span class="muted">Les emplacements privés restent cachés aux visiteurs.</span></div><div id="map" class="map-canvas" role="application" aria-label="Carte interactive des vergers"></div><div id="map-list" class="map-list"></div>');
  }
  async function notificationsView() {
    const d=await get('/api/notifications');
    const rows=d.map(n=>tr([n.read_at?'':'<span class="unread-dot"></span>', '<b>'+esc(n.title)+'</b><small>'+esc(n.body)+'</small>',frdate(n.created_at?.slice(0,10)),n.read_at?'Lu':'<button class="text-link" data-action="read-notification" data-id="'+n.id+'">Marquer comme lu</button>']));
    return section('Notifications','Les messages utiles de votre activité coopérative.','<div class="panel">'+table(['','Message','Date','État'],rows)+'</div>');
  }


  async function accountsView() {
    const [users,requests]=await Promise.all([get('/api/users'),get('/api/registration-requests')]);
    const urows=users.map(x=>tr([esc(x.name),esc(x.email),esc(ROLES[x.role]||x.role),x.active?'Actif':'Désactivé',frdate(x.created_at?.slice(0,10))]));
    const rrows=requests.map(x=>tr(['<b>'+esc(x.name)+'</b><small>'+esc(x.email)+' · '+esc(x.phone||'—')+'</small>',esc(x.orchard_summary),badge(x.status),x.status==='pending'?'<button class="btn small primary" data-action="approve" data-id="'+x.id+'">Approuver</button> <button class="btn small danger" data-action="reject" data-id="'+x.id+'">Refuser</button>':'—']));
    const usersForm=form('Créer un compte équipe',input('Nom complet','name','text',{required:true})+input('Adresse e-mail','email','email',{required:true})+input('Mot de passe (12 caractères minimum)','password','password',{required:true})+select('Rôle','role',[['collection_manager',ROLES.collection_manager],['team_lead',ROLES.team_lead],['logistics_manager',ROLES.logistics_manager],['mill_manager',ROLES.mill_manager],['admin',ROLES.admin]]),'Créer le compte');
    return section('Comptes & adhésions','Examinez les demandes d’agriculteurs et gérez les accès de l’équipe.','<div class="panel"><h2>Demandes d’adhésion</h2>'+table(['Candidat','Exploitation','État','Décision'],rrows)+'</div><div class="content-gap">'+usersForm+'</div><div class="content-gap panel"><h2>Comptes actifs</h2>'+table(['Nom','E-mail','Rôle','État','Créé le'],urows)+'</div>');
  }
  async function settingsView() {
    const d=await get('/api/settings');
    return section('Paramètres','Ajustez les règles opérationnelles de la coopérative.','<div class="settings-layout"><div class="panel">'+form('Règles de récolte',input('Seuil de maturité entre 0 et 1','maturity_threshold','number',{required:true,min:'0',max:'1',step:'.01',value:d.maturity_threshold})+input('Durée de verrouillage en minutes','login_lock_minutes','number',{required:true,min:'1',step:'1',value:d.login_lock_minutes})+input('Tentatives de connexion avant blocage','max_login_attempts','number',{required:true,min:'1',step:'1',value:d.max_login_attempts}),'Enregistrer les paramètres')+'</div><div class="panel settings-note"><div class="eyebrow">SÉCURITÉ & CONFIDENTIALITÉ</div><h2>La clé Gemini reste côté serveur.</h2><p>La clé n’est pas renvoyée au navigateur. Le chat transmet une question, le rôle et des statistiques agricoles agrégées; évitez d’y saisir des données personnelles ou confidentielles.</p><p>La clé se configure dans le fichier local <code>.env</code>.</p></div></div>');
  }
  async function xmlView() {
    const logs=S.user.role==='admin'?await get('/api/xml/logs'):[];
    const logRows=logs.map(x=>tr([esc(x.direction),esc(x.kind),esc(x.filename||'—'),badge(x.status),esc(x.message||'—'),frdate(x.created_at?.slice(0,10))]));
    const schemaOptions=[['references','Référentiels'],['weather','Météo'],['maturity','Maturité'],['capacity','Capacité'],['harvest','Récolte'],['alert','Alerte']];
    const tools='<div class="xml-grid"><form class="panel-form xml-form"><h3>Valider ou importer un XML</h3><div class="form-grid">'+select('Type de document','kind',schemaOptions)+(S.user.role==='admin'?select('Opération','xml_operation',[['validate','Valider avec le XSD'],['import','Valider et importer']]):'<input type="hidden" name="xml_operation" value="validate">')+'<label class="wide">Fichier XML<input type="file" name="xml_file" accept=".xml,text/xml,application/xml" required></label></div><div class="form-actions"><button class="btn primary" type="submit">Traiter le fichier</button></div><p class="muted">Le contenu doit respecter le schéma XSD associé au type sélectionné.</p></form><article class="panel xml-export"><div class="eyebrow">RAPPORT DE SAISON</div><h3>Exporter un rapport XML</h3><p>Générez un récapitulatif XML des récoltes, des quantités et des tournées.</p><button class="btn" data-action="xml-export">Générer l’export</button><pre id="xml-result" class="xml-result" hidden></pre></article></div>';
    return section('Échanges XML','Importez des données validées par schéma ou exportez un rapport de campagne.',tools+(S.user.role==='admin'?'<div class="content-gap panel"><h2>Journal des échanges</h2>'+table(['Sens','Type','Fichier','État','Message','Date'],logRows)+'</div>':''));
  }
  async function helpView() {
    return section('Centre d’aide','Guides pratiques pour les principaux parcours de la coopérative.','<div class="help-layout"><section class="panel help-guides"><div class="eyebrow">PARCOURS RAPIDES</div><h2>Comment puis-je vous aider ?</h2><details open><summary>Je veux déclarer une récolte</summary><p>Ouvrez <b>Récoltes</b>, choisissez votre verger, indiquez une date et un volume estimé. La demande apparaît au responsable de collecte pour examen.</p></details><details><summary>Je veux planifier une tournée</summary><p>Validez d’abord les demandes admissibles. Dans la page Récoltes, saisissez leurs identifiants et une date, puis affectez les ressources dans Tournées.</p></details><details><summary>Je dois signaler un problème</summary><p>Dans Alertes, sélectionnez le verger et décrivez le problème. Le responsable de collecte reçoit une notification.</p></details><details><summary>Je veux vérifier la maturité</summary><p>Une tournée affiche un avertissement si la maturité est sous le seuil configuré. Un responsable peut confirmer une exception.</p></details><div class="notice">L’assistant IA répond aux questions générales sur OliveConnect. N’envoyez aucun mot de passe, secret ou renseignement personnel.</div></section><section class="panel chat-panel"><div class="chat-head"><div><div class="eyebrow">ASSISTANT OLIVECONNECT</div><h2>Une question ?</h2></div><button class="text-link" data-action="chat-clear">Nouvelle discussion</button></div><div id="chat-messages" class="chat-messages" aria-live="polite"><div class="chat-msg assistant">Bonjour ! Je peux vous guider dans l’application et expliquer les parcours de la coopérative.</div></div><form id="chat-form" class="chat-form"><textarea id="chat-input" name="message" maxlength="3000" placeholder="Écrivez votre question…" aria-label="Votre question" required></textarea><button class="btn primary" type="submit">Envoyer <span>↑</span></button></form><p class="muted chat-hint">Gemini · Réponses selon disponibilité et quota du service.</p></section></div>');
  }
  async function bindChat() {
    const root=$('#chat-messages');
    if(S.chatId && !S.chat.length) {
      try {S.chat=await get('/api/help/history?conversation_id='+encodeURIComponent(S.chatId))}
      catch {S.chat=[];S.chatId=''}
    }
    if(S.chat.length) root.innerHTML=S.chat.map(m=>'<div class="chat-msg '+(m.role==='model'?'assistant':'user')+'">'+esc(m.content)+'</div>').join('');
    root.scrollTop=root.scrollHeight;
  }
  async function sendChat() {
    const box=$('#chat-input'), msg=box?.value.trim(); if(!msg||S.busy)return;
    const root=$('#chat-messages'); S.chat.push({role:'user',content:msg}); S.busy=true; box.value='';
    root.innerHTML=S.chat.map(m=>'<div class="chat-msg '+(m.role==='model'?'assistant':'user')+'">'+esc(m.content)+'</div>').join('')+'<div class="chat-msg assistant pending">OliveConnect réfléchit…</div>';root.scrollTop=root.scrollHeight;
    try {
      const r=await post('/api/help/chat',{message:msg,conversation_id:S.chatId||undefined}); S.chatId=r.conversation_id;localStorage.setItem('oc-chat-id',S.chatId);S.chat.push({role:'model',content:r.answer});
    } catch(e) {
      S.chat.pop();
      const text=e.status===429?'Le quota gratuit de Gemini est atteint. Réessayez après le délai de renouvellement de la limite.':e.status===503?'Le service Gemini est temporairement indisponible ou non configuré. Vous pouvez utiliser les guides écrits à gauche.':e.message;
      toast(text,true);
    } finally {S.busy=false; root.innerHTML=S.chat.map(m=>'<div class="chat-msg '+(m.role==='model'?'assistant':'user')+'">'+esc(m.content)+'</div>').join('')||'<div class="chat-msg assistant">Bonjour ! Posez votre question sur les parcours OliveConnect.</div>';root.scrollTop=root.scrollHeight}
  }
  const VIEWS={home:homeView,login:loginView,register:registerView,info:infoView,dashboard:dashboardView,orchards:orchardsView,harvests:harvestsView,alerts:alertsView,tours:toursView,tracking:trackingView,resources:resourcesView,calendar:calendarView,mill:millView,map:mapView,notifications:notificationsView,accounts:accountsView,settings:settingsView,xml:xmlView,help:helpView};
  async function initMap() {
    const host=$('#map'); if(!host)return;
    try {
      const places=await get('/api/map'), list=$('#map-list');
      list.innerHTML=places.length?places.map(p=>'<article class="map-place"><span class="map-pin">●</span><div><b>'+esc(p.name)+'</b><small>'+num(p.area_ha)+' ha · '+esc(p.variety||'Variété non précisée')+' · '+esc(statusLabel[p.status]||p.status)+(p.maturity_score==null?'':' · maturité '+Math.round(p.maturity_score*100)+'%')+'</small></div>'+(['team_lead','collection_manager','admin'].includes(S.user?.role)?'<button class="text-link" data-action="orchard-status" data-id="'+p.id+'" data-status="'+(p.status==='in_progress'?'completed':p.status==='completed'?'available':'in_progress')+'">Mettre à jour</button>':'')+'</article>').join(''):'<div class="empty">Aucun verger partagé pour le moment.</div>';
      if(!window.L){host.innerHTML='<div class="map-fallback">La carte nécessite une connexion pour charger ses tuiles. Les vergers partagés sont listés ci-dessous.</div>';return}
      const map=L.map(host).setView([34.74,10.76],9);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:18,attribution:'© OpenStreetMap'}).addTo(map);
      const coords=[];
      places.forEach(p=>{if(p.latitude==null||p.longitude==null)return;const marker=L.marker([p.latitude,p.longitude]).addTo(map);marker.bindPopup('<b>'+esc(p.name)+'</b><br>'+num(p.area_ha)+' ha · '+esc(p.variety||''));coords.push([p.latitude,p.longitude])});
      if(coords.length>1)map.fitBounds(coords,{padding:[25,25]});
    }catch(e){host.innerHTML='<div class="map-fallback">'+esc(e.message)+'</div>'}
  }


  async function submitForm(f) {
    if(f.id==='chat-form'){await sendChat();return}
    const d=formData(f);
    for(const k of Object.keys(d)) {
      if(d[k]==='')delete d[k];
      else if(d[k]==='true')d[k]=true;
      else if(d[k]==='false')d[k]=false;
    }
    if(S.route==='login') {
      await post('/api/auth/login',d); await refreshSession(); finish('Connexion réussie.','dashboard');return;
    }
    if(S.route==='register') {
      await post('/api/registration-requests',d); f.reset();toast('Votre demande a été transmise à la coopérative.');return;
    }
    if(S.route==='orchards') {
      ['latitude','longitude','area_ha','tree_count'].forEach(k=>{if(d[k]!==undefined)d[k]=Number(d[k])});
      await post('/api/orchards',d);finish('Verger ajouté.');return;
    }
    if(S.route==='harvests') {
      if(d.harvest_ids_text!==undefined) {
        d.harvest_ids=d.harvest_ids_text.split(',').map(x=>Number(x.trim())).filter(Boolean);delete d.harvest_ids_text;
        if(d.lead_user_id)d.lead_user_id=Number(d.lead_user_id);if(d.maturity_override!==true)delete d.maturity_override;
        await post('/api/tours',d);finish('Tournée planifiée.','tours');return;
      }
      d.orchard_id=Number(d.orchard_id);d.estimated_kg=Number(d.estimated_kg);
      await post('/api/harvests',d);finish('Demande de récolte transmise.');return;
    }
    if(S.route==='alerts') {
      d.orchard_id=Number(d.orchard_id);await post('/api/alerts',d);finish('Alerte transmise.');return;
    }
    if(S.route==='tours') {
      if(d.resource_ids || d.resource_id) {
        const ids=d.resource_ids? (Array.isArray(d.resource_ids)?d.resource_ids:[d.resource_ids]):[d.resource_id];
        const assignments=ids.map(id=>({resource_id:Number(id),quantity:1}));
        await post('/api/tours/assign',{tour_id:Number(d.tour_id),assignments});finish('Ressources affectées.');return;
      }
    }
    if(S.route==='tracking') {
      ['tour_id','harvest_id','bin_id','quantity_kg'].forEach(k=>{if(d[k]!==undefined)d[k]=Number(d[k])});
      await post('/api/harvest-entries',d);finish('Quantité enregistrée.');return;
    }
    if(S.route==='resources') {
      ['quantity','capacity_kg'].forEach(k=>{if(d[k]!==undefined)d[k]=Number(d[k])});
      await post('/api/resources',d);finish('Ressource ajoutée.');return;
    }
    if(S.route==='calendar') {
      d.resource_id=Number(d.resource_id);await post('/api/calendar/blocks',d);finish('Indisponibilité enregistrée.');return;
    }
    if(S.route==='mill') {
      if(d.mill_name!==undefined){d.capacity_kg=Number(d.capacity_kg);await post('/api/capacities',d);finish('Capacité enregistrée.');return}
      ['id','weight_kg'].forEach(k=>{if(d[k]!==undefined)d[k]=Number(d[k])});
      await patch('/api/deliveries/weight',d);finish('Pesée enregistrée.');return;
    }
    if(S.route==='accounts') {
      await post('/api/users',d);finish('Compte créé.');return;
    }
    if(S.route==='settings') {
      await put('/api/settings',{settings:d});finish('Paramètres enregistrés.');return;
    }
    if(S.route==='xml') {
      const file=f.querySelector('input[type=file]')?.files?.[0];if(!file)throw new Error('Choisissez un fichier XML.');
      const xml=await file.text(), kind=d.kind, filename=file.name;
      if(d.xml_operation==='validate') {
        const r=await post('/api/xml/validate',{kind,xml,filename});toast('XML conforme au schéma '+r.root+'.');
      } else {
        const r=await post('/api/xml/import',{kind,xml,filename});finish(r.imported+' élément(s) importé(s).');return;
      }
      f.reset();return;
    }
  }
  async function maturityCheck(btn) {
    const f=btn.closest('form'), box=f?.querySelector('[name=harvest_ids_text]'), ids=(box?.value||'').split(',').map(x=>Number(x.trim())).filter(Number.isFinite);
    if(!ids.length){toast('Saisissez les identifiants de récolte à vérifier.',true);return}
    try{const r=await post('/api/maturity/check',{harvest_ids:ids});let out=f.querySelector('.maturity-results');if(!out){out=document.createElement('div');out.className='notice maturity-results';f.appendChild(out)}out.textContent=r.issues.length?r.issues.map(x=>x.orchard+': maturité '+(x.maturity==null?'non mesurée':Math.round(x.maturity*100)+'%')+' (seuil '+Math.round(x.threshold*100)+'%), date suggérée '+x.suggested_date).join('\n'):'Aucun avertissement de maturité pour ces demandes.';out.classList.toggle('warning',r.issues.length>0)}catch(e){notifyError(e)}
  }
  async function reviewRequest(btn) {
    const decision=btn.dataset.action==='approve'?'approved':'rejected';
    let password='',note='';
    if(decision==='approved'){password=window.prompt('Définissez un mot de passe temporaire pour le compte (12 caractères minimum).')||'';if(password.length<12){toast('Mot de passe non valide (12 caractères minimum).',true);return}}
    else {note=window.prompt('Indiquez le motif du refus.')||'';if(!note.trim()){toast('Un motif est requis pour refuser la demande.',true);return}}
    try{await patch('/api/registration-requests/review',{id:Number(btn.dataset.id),decision,password,note});finish(decision==='approved'?'Adhésion approuvée.':'Demande refusée.')}
    catch(e){notifyError(e)}
  }
  async function harvestDecision(btn) {
    const decision=btn.dataset.decision, note=decision==='rejected'?(window.prompt('Motif du refus :')||''):'';
    if(decision==='rejected'&&!note.trim()){toast('Un motif est requis pour refuser la récolte.',true);return}
    try{await patch('/api/harvests/'+btn.dataset.id+'/decision',{decision,note});finish(decision==='approved'?'Demande validée.':'Demande refusée.')}
    catch(e){notifyError(e)}
  }
  async function alertState(btn) {
    const status=btn.dataset.status, action=status==='treated'?(window.prompt('Action ou conclusion :')||''):'Signalement pris en charge.';
    if(status==='treated'&&!action.trim()){toast('Précisez l’action avant de clôturer.',true);return}
    try{await patch('/api/alerts/'+btn.dataset.id+'/treat',{status,action});finish(status==='treated'?'Alerte clôturée.':'Alerte prise en charge.')}
    catch(e){notifyError(e)}
  }
  async function orchardStatus(btn) {
    const status=btn.dataset.status;
    try{await patch('/api/orchards/'+btn.dataset.id,{status});finish('État du verger mis à jour.')}
    catch(e){notifyError(e)}
  }
  async function tourProgress(btn) {
    try{await patch('/api/tours/progress',{tour_id:Number(btn.dataset.id),status:btn.dataset.status});finish(btn.dataset.status==='completed'?'Tournée terminée.':'Tournée démarrée.')}
    catch(e){notifyError(e)}
  }
  async function cancelHarvest(btn) {
    if(!confirm('Annuler cette demande de récolte ?'))return;
    try{await patch('/api/harvests/'+btn.dataset.id,{action:'cancel'});finish('Demande annulée.')}
    catch(e){notifyError(e)}
  }
  async function markRead(btn) {
    try{await patch('/api/notifications/read',{id:Number(btn.dataset.id)});finish('Notification marquée comme lue.')}
    catch(e){notifyError(e)}
  }
  async function receiveDelivery(btn) {
    try{await patch('/api/deliveries/receive',{id:Number(btn.dataset.id)});finish('Réception confirmée.')}
    catch(e){notifyError(e)}
  }
  async function exportXml() {
    try {
      const r=await post('/api/xml/export/report',{}), pre=$('#xml-result');
      pre.hidden=false;pre.textContent=r.xml;
      const blob=new Blob([r.xml],{type:'application/xml;charset=utf-8'}), url=URL.createObjectURL(blob), a=document.createElement('a');
      a.href=url;a.download=r.filename;a.click();URL.revokeObjectURL(url);toast('Rapport XML généré et téléchargé.');
    }catch(e){notifyError(e)}
  }
  async function toggleResource(btn) {
    const state=btn.dataset.state;
    try{await patch('/api/resources/'+btn.dataset.id,{name:btn.dataset.name,state,quantity:Number(btn.dataset.qty),capacity_kg:Number(btn.dataset.cap),active:true});finish('Disponibilité mise à jour.')}
    catch(e){notifyError(e)}
  }
  async function start() {
    try{await refreshSession()}catch{S.user=null;S.csrf='';S.demo=false}
    S.route=location.hash.slice(1)||'home';
    if(S.user && ['home','login','register'].includes(S.route))S.route='dashboard';
    render();
  }
  start();
})();
