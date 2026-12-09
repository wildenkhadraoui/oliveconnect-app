'use strict';
(function () {
  const $ = (s, root=document) => root.querySelector(s);
  const S = {user:null, csrf:'', demo:false, route:'home', cache:{}, chatId:localStorage.getItem('oc-chat-id')||'', chat:[], busy:false, registrationResult:null, map:null, mapMarkers:{}, mapShapes:{}, mapPlaces:[], selectedMapId:null, selectedPlotId:null, mapLayers:{maturity:true,weather:false}, mapBase:'satellite', mapBaseTiles:{}, mapDraw:{plotId:null,orchardId:null,points:[],preview:null,vertices:null}, resourceRecords:[]};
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
  const PUBLIC_ROUTES = new Set(['home','login','register','map','info','help']);
  const esc = v => String(v==null?'':v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const val = (o,k,d='') => o && o[k]!=null ? o[k] : d;
  const today = () => new Date().toISOString().slice(0,10);
  const future = () => {let d=new Date();d.setDate(d.getDate()+1);return d.toISOString().slice(0,10)};
  const frdate = x => x ? new Date(x+'T12:00:00').toLocaleDateString('fr-FR') : '—';
  const num = (x,d=0) => Number(x||d).toLocaleString('fr-FR');
  const statusLabel = {pending:'En attente',pending_review:'À examiner',approved:'Validée',rejected:'Refusée',scheduled:'Planifiée',in_progress:'En cours',completed:'Terminée',cancelled:'Annulée',new:'Nouvelle',treated:'Traitée',planned:'Planifiée',available:'Disponible',unavailable:'Indisponible',maintenance:'Maintenance',in_transit:'En route',received:'Réceptionnée'};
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
  const del = p=>api(p,'DELETE');
  const put = (p,b)=>api(p,'PUT',b);
  function notifyError(e) {
    if(e.status===429 || /quota|limite|trop de requêtes/i.test(e.message)) toast('Limite atteinte. Réessayez un peu plus tard.',true);
    else toast(e.message||'Une erreur est survenue.',true);
  }
  function routeForCurrentUser(route) {
    const allowed=S.user?new Set((NAV[S.user.role]||[]).map(x=>x[0])):PUBLIC_ROUTES;
    return allowed.has(route)?route:(S.user?'dashboard':'home');
  }
  function go(route) {
    const safeRoute=routeForCurrentUser(route);
    if(safeRoute!==route)toast(S.user?'Cette page n’est pas disponible pour votre profil.':'Connectez-vous pour accéder à cet espace.',true);
    if(safeRoute==='register' && S.route!=='register')S.registrationResult=null;
    S.route=safeRoute; history.pushState({route:safeRoute},'', '#'+safeRoute); render();
  }
  function renderNav() {
    const sidebar=$('#sidebar'),topbar=$('#topbar');
    if(!S.user) {
      document.body.classList.add('visitor-mode');
      sidebar.innerHTML=''; sidebar.setAttribute('aria-hidden','true');
      const links=[['home','Accueil'],['map','Carte des vergers'],['info','La coopérative'],['help','Aide en ligne']];
      topbar.className='topbar public-topbar';
      topbar.innerHTML='<button class="public-brand" data-route="home" aria-label="OliveConnect, accueil"><span class="brand-mark">O</span><span><b>OliveConnect</b><small>COOPÉRATIVE OLÉICOLE · SFAX</small></span></button><nav class="public-nav" aria-label="Navigation publique">'+links.map(x=>'<button class="public-nav-item '+(S.route===x[0]?'active':'')+'" data-route="'+x[0]+'">'+x[1]+'</button>').join('')+'</nav><div class="public-actions"><span class="visitor-chip">Visiteur</span><button class="btn ghost" data-route="login"><span class="desktop-label">Se connecter</span><span class="mobile-label">Connexion</span></button><button class="btn primary" data-route="register"><span class="desktop-label">Demander l’adhésion</span><span class="mobile-label">S’inscrire</span></button></div>';
      return;
    }
    document.body.classList.remove('visitor-mode'); sidebar.removeAttribute('aria-hidden'); topbar.className='topbar';
    const role=S.user.role, links=NAV[role]||NAV.visitor;
    sidebar.innerHTML='<div class="brand"><span class="brand-mark">O</span><span>Olive<span class="brand-light">Connect</span><small>COOPÉRATIVE DE SFAX</small></span></div><nav>'+links.map(x=>'<button class="nav-item '+(S.route===x[0]?'active':'')+'" data-route="'+x[0]+'"><span class="nav-dot"></span>'+x[1]+'</button>').join('')+'</nav><div class="sidebar-bottom"><div class="season-chip">● <span>Saison de récolte</span></div><div class="profile-mini"><div class="avatar">'+esc((S.user?.name||'V').slice(0,1).toUpperCase())+'</div><div><b>'+esc(S.user?.name||'Visiteur')+'</b><small>'+esc(ROLES[role])+'</small></div></div></div>';
    topbar.innerHTML='<button class="mobile-menu" data-action="menu" aria-label="Ouvrir le menu">☰</button><div class="topbar-title">'+esc((links.find(x=>x[0]===S.route)||['','OliveConnect'])[1])+'</div><div class="topbar-right"><span class="top-date">'+new Date().toLocaleDateString('fr-FR',{weekday:'long',day:'numeric',month:'long'})+'</span>'+(S.demo?'<span class="top-date">Mode démo local</span>':'<button class="avatar top-avatar" data-action="logout" title="Déconnexion">'+esc(S.user.name.slice(0,1).toUpperCase())+'</button>')+'</div>';
  }
  async function refreshSession(){const x=await get('/api/session');S.user=x.user;S.csrf=x.csrf||'';S.demo=Boolean(x.demo)}
  function loadData(path,key=S.route) {return get(path).then(x=>{S.cache[key]=x;return x})}
  async function render() {
    if(S.map){S.map.remove();S.map=null;S.mapMarkers={}}
    renderNav();
    const root=$('#app'); root.innerHTML='<div class="loading"><span></span>Chargement de l’espace…</div>';
    try {
      const view=VIEWS[S.route]||VIEWS.home;
      root.innerHTML=await view();
      if(S.route==='map') setTimeout(initMap,50);
      if(S.route==='help') bindChat();
    } catch(e) {root.innerHTML='<div class="error-panel"><h2>Cette page n’a pas pu charger</h2><p>'+esc(e.message)+'</p><button class="btn" data-action="reload">Réessayer</button></div>'}
  }
  window.addEventListener('popstate',()=>{const requested=location.hash.slice(1)||'home';S.route=routeForCurrentUser(requested);if(S.route!==requested)history.replaceState({route:S.route},'','#'+S.route);render()});
  document.addEventListener('click',async e=>{
    const route=e.target.closest('[data-route]'); if(route){e.preventDefault();go(route.dataset.route);return}
    const btn=e.target.closest('[data-action]');if(!btn)return;
    const act=btn.dataset.action;
    if(act==='menu'){$('#sidebar').classList.toggle('open');return}
    if(act==='focus-orchard'){selectMapOrchard(btn.dataset.id);return}
    if(act==='map-layer'){
      const layer=btn.dataset.layer;S.mapLayers[layer]=!S.mapLayers[layer];btn.classList.toggle('active',S.mapLayers[layer]);
      if(S.map)S.mapPlaces.forEach(p=>{const marker=S.mapMarkers[p.id];if(marker)marker.setIcon(mapMarkerIcon(p));(S.mapShapes[p.id]||[]).forEach(shape=>styleMapShape(shape,p))});
      const detail=S.mapPlaces.find(p=>String(p.id)===String(S.selectedMapId));const pane=$('#map-detail');if(pane)pane.innerHTML=mapDetailMarkup(detail);
      if(layer==='weather'&&S.mapLayers.weather&&!S.mapPlaces.some(p=>p.weather_rain_mm!=null))toast('Aucun flux météo n’a encore été importé.',true);
      return;
    }
    if(act==='map-base'){
      const name=btn.dataset.base;if(S.map&&S.mapBaseTiles[name]){Object.values(S.mapBaseTiles).forEach(tile=>S.map.removeLayer(tile));S.mapBaseTiles[name].addTo(S.map);S.mapBase=name;document.querySelectorAll('[data-action="map-base"]').forEach(x=>x.classList.toggle('active',x.dataset.base===name));const label=$('#map-basemap-label');if(label)label.textContent=name==='satellite'?'Satellite · Esri World Imagery':'Plan · OpenStreetMap';const attribution=$('#map-attribution');if(attribution)attribution.textContent=name==='satellite'?'Sources: Esri, Maxar, Earthstar Geographics, and the GIS User Community':'© OpenStreetMap contributors'}
      return;
    }
    if(act==='map-home'){if(S.map)S.map.setView([34.74,10.76],10,{animate:true});return}
    if(act==='map-reset'){document.querySelectorAll('#map-filter-status,#map-filter-variety,#map-filter-maturity').forEach(x=>x.value='all');filterMapPlaces();return}
    if(act==='draw-boundary'){startMapDrawing(btn);return}
    if(act==='map-draw-undo'){S.mapDraw.points.pop();refreshMapDrawing();return}
    if(act==='map-draw-cancel'){cancelMapDrawing();return}
    if(act==='map-draw-save'){await saveMapDrawing();return}
    if(act==='logout'){try{await post('/api/auth/logout',{});S.user=null;S.csrf='';S.route='home';toast('Vous êtes déconnecté.');render()}catch(err){notifyError(err)}return}
    if(act==='reload'){render();return}
    if(act==='approve' || act==='reject'){openRegistrationReview(btn);return}
    if(act==='close-review'){$('#dialog-root').innerHTML='';return}
    if(act==='edit-harvest'){openHarvestEditor(btn);return}
    if(act==='close-harvest-editor'){$('#dialog-root').innerHTML='';return}
    if(act==='edit-resource'){openResourceEditor(btn);return}
    if(act==='close-resource-editor'){$('#dialog-root').innerHTML='';return}
    if(act==='delete-resource'){deleteResource(btn);return}
    if(act==='resource-export'){exportResourcesXml();return}
    if(act==='edit-user'){openUserEditor(btn);return}
    if(act==='close-user-editor'){$('#dialog-root').innerHTML='';return}
    if(act==='decision'){harvestDecision(btn);return}
    if(act==='maturity-check'){maturityCheck(btn);return}
    if(act==='alert-state'){alertState(btn);return}
    if(act==='orchard-status'){orchardStatus(btn);return}
    if(act==='tour-progress'){tourProgress(btn);return}
    if(act==='cancel-harvest'){cancelHarvest(btn);return}
    if(act==='read-notification'){markRead(btn);return}
    if(act==='receive'){receiveDelivery(btn);return}
    if(act==='xml-export'){exportXml($('#performance-period')?.value||btn.dataset.period||'season');return}
    if(act==='chat-send'){sendChat();return}
    if(act==='chat-clear'){S.chat=[];S.chatId='';localStorage.removeItem('oc-chat-id');render();return}
  });
  document.addEventListener('change',e=>{
    if(e.target.matches('[data-map-filter]')){filterMapPlaces();return}
    if(e.target.id==='performance-period'&&S.route==='dashboard'){loadPerformancePanel(e.target.value);return}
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
    return '<section class="visitor-hero"><div class="visitor-hero-copy"><div class="eyebrow">COOPÉRATIVE OLÉICOLE · SFAX</div><h1>La saison des olives,<br><em>ensemble.</em></h1><p>Découvrez les vergers partagés, comprenez le parcours de collecte et posez vos questions. Vous pouvez explorer OliveConnect sans créer de compte.</p><div class="visitor-hero-actions"><button class="btn primary" data-route="map">Voir la carte des vergers <span>→</span></button><button class="btn ghost" data-route="register">Demander l’adhésion</button></div><div class="visitor-login-note">Vous avez déjà un compte ? <button class="text-link" data-route="login">Se connecter</button></div></div><div class="visitor-hero-art" aria-hidden="true"><div class="visitor-sun"></div><div class="visitor-tree tree-one">♣</div><div class="visitor-tree tree-two">♣</div><div class="visitor-row row-one"></div><div class="visitor-row row-two"></div><div class="visitor-art-label">SFAX · TUNISIE</div></div></section><section class="visitor-section"><div class="visitor-section-heading"><div><div class="eyebrow">ESPACE PUBLIC</div><h2>Que souhaitez-vous faire ?</h2></div><p>Ces parcours sont ouverts aux visiteurs, sans connexion.</p></div><div class="visitor-cases"><article class="visitor-case"><span class="visitor-case-icon">⌖</span><div class="eyebrow">01 · VERGERS</div><h3>Consulter la carte</h3><p>Parcourez les vergers partagés et consultez leurs informations publiques.</p><button class="text-link" data-route="map">Explorer la carte →</button></article><article class="visitor-case"><span class="visitor-case-icon">◉</span><div class="eyebrow">02 · COOPÉRATIVE</div><h3>Découvrir OliveConnect</h3><p>Comprenez comment agriculteurs et équipes organisent la collecte.</p><button class="text-link" data-route="info">Lire la présentation →</button></article><article class="visitor-case"><span class="visitor-case-icon">?</span><div class="eyebrow">03 · AIDE</div><h3>Poser une question</h3><p>Consultez les guides ou demandez de l’aide en ligne, sans compte.</p><button class="text-link" data-route="help">Ouvrir le centre d’aide →</button></article><article class="visitor-case"><span class="visitor-case-icon">＋</span><div class="eyebrow">04 · ADHÉSION</div><h3>Rejoindre la coopérative</h3><p>Envoyez votre demande. Un administrateur examine chaque dossier avant d’activer un compte.</p><button class="text-link" data-route="register">Remplir la demande →</button></article></div></section>';
  }
  async function loginView() {
    return section('Connexion','Votre espace s’ouvre selon le rôle associé à votre compte.','<div class="auth-layout"><aside class="auth-welcome"><div class="eyebrow">VOTRE ESPACE OLIVECONNECT</div><h2>Bienvenue<br>à la coopérative.</h2><p>Connectez-vous avec le compte activé par l’administrateur. Les menus et outils s’adaptent ensuite à votre profil.</p><div class="auth-role-list"><span>Agriculteur</span><span>Responsable de collecte</span><span>Équipe, logistique, pressoir</span><span>Administrateur</span></div><button class="btn light" data-route="home">Continuer comme visiteur</button></aside><div class="auth-form-column">'+form('Se connecter',input('Adresse e-mail','email','email',{required:true,placeholder:'vous@exemple.tn'})+input('Mot de passe','password','password',{required:true}),'Se connecter')+'<p class="muted">Pas encore de compte agriculteur ? <button class="text-link" data-route="register">Demander l’adhésion</button></p><p class="muted">Votre demande doit d’abord être validée par l’administrateur.</p></div></div>');
  }
  async function registerView() {
    if(S.registrationResult) return section('Demande reçue','Votre dossier a bien été transmis à l’administrateur.','<article class="registration-success"><div class="success-mark">✓</div><div class="eyebrow">ADHÉSION · RÉFÉRENCE '+esc(S.registrationResult.id)+'</div><h2>Votre demande est en attente de validation.</h2><p>L’administrateur va examiner vos coordonnées et les informations sur votre exploitation. Le compte agriculteur sera activé après approbation.</p><div class="request-status"><span>État de la demande</span>'+badge(S.registrationResult.status)+'</div><div class="notice">Gardez la même adresse e-mail. Après validation, vous pourrez vous connecter avec les accès communiqués par la coopérative.</div><div class="form-actions"><button class="btn primary" data-route="home">Retour à l’accueil</button><button class="btn ghost" data-route="help">Besoin d’aide ?</button></div></article>');
    return section('Demander l’adhésion','Envoyez votre candidature comme agriculteur. Un administrateur la validera avant l’ouverture de votre compte.','<div class="registration-layout"><aside class="registration-steps"><div class="eyebrow">COMMENT ÇA MARCHE</div><h2>Un accès après validation.</h2><ol><li><b>Vous envoyez votre demande</b><span>Indiquez vos coordonnées et présentez votre exploitation.</span></li><li><b>L’administrateur l’examine</b><span>Le dossier apparaît dans « Comptes & adhésions ».</span></li><li><b>Vous recevez l’accès</b><span>Après approbation, votre compte agriculteur peut se connecter.</span></li></ol><div class="notice">Cette demande ne crée pas un compte instantanément. Les autres rôles d’équipe sont créés par un administrateur.</div></aside><div class="registration-form">'+form('Vos coordonnées',input('Nom complet','name','text',{required:true,placeholder:'Prénom et nom'})+input('Adresse e-mail','email','email',{required:true,placeholder:'vous@exemple.tn'})+input('Téléphone','phone','tel',{required:true,placeholder:'+216 …'})+textarea('Votre exploitation et vos vergers','orchard_summary'),'Envoyer la demande')+'<p class="muted">Vous avez déjà un compte actif ? <button class="text-link" data-route="login">Se connecter</button></p></div></div>');
  }
  async function infoView() {
    const d=await get('/api/public/info');
    return section('La coopérative','Présentation, adhésion et contact, consultables sans compte.','<div class="public-info-grid"><article class="public-info-card public-info-main"><div class="eyebrow">PRÉSENTATION · '+esc(d.region)+' · TUNISIE</div><h2>Une saison mieux coordonnée, du verger au pressoir.</h2><p>'+esc(d.description)+'</p><p>OliveConnect relie les agriculteurs, la collecte, les équipes de terrain, la logistique et le pressoir. Chaque profil retrouve uniquement les outils adaptés à sa mission.</p><div class="info-role-grid"><div><b>Agriculteurs</b><span>Vergers, récoltes, alertes et suivi.</span></div><div><b>Équipe de collecte</b><span>Demandes, maturité, tournées et alertes.</span></div><div><b>Logistique & équipes</b><span>Ressources et avancement des tournées.</span></div><div><b>Pressoir</b><span>Réceptions, poids, qualité et capacité.</span></div></div></article><aside class="public-info-side"><article class="public-info-card"><div class="eyebrow">ADHÉSION</div><h3>Vous êtes agriculteur ?</h3><p>Envoyez vos coordonnées et les informations de votre exploitation. L’administrateur valide la demande avant l’activation du compte.</p><button class="btn primary" data-route="register">Demander l’adhésion →</button></article><article class="public-info-card contact-card"><div class="eyebrow">CONTACT & AIDE</div><h3>Une question sur la coopérative ?</h3><p>Consultez les guides pratiques ou utilisez l’aide en ligne. Aucune connexion n’est nécessaire.</p><button class="btn ghost" data-route="help">Contacter l’aide en ligne →</button></article></aside></div>');
  }
  async function dashboardView() {
    const [d,performance]=await Promise.all([get('/api/dashboard'),S.user.role==='collection_manager'?get('/api/performance?period=season'):Promise.resolve(null)]), n=d.unread_notifications||0;
    const base='<div class="stats-grid">'+card('Vergers suivis',num(d.orchards),'dans votre périmètre','♧')+card('Demandes de récolte',num(d.open_harvests),'à chaque étape','↗')+card('Alertes ouvertes',num(d.open_alerts),'à surveiller','!')+card('Notifications',num(n),'messages récents','◉')+'</div>';
    const detail='<div class="dashboard-grid"><article class="panel"><div class="panel-head"><div><div class="eyebrow">VOTRE ESPACE</div><h2>Aller à l’essentiel</h2></div></div><div class="quick-links">'+(S.user.role==='farmer'?'<button data-route="orchards">♧ <span>Gérer mes vergers</span> →</button><button data-route="harvests">↗ <span>Déclarer une récolte</span> →</button><button data-route="alerts">! <span>Signaler un problème</span> →</button>':S.user.role==='collection_manager'?'<button data-route="harvests">↗ <span>Examiner les demandes</span> →</button><button data-route="tours">◷ <span>Planifier une tournée</span> →</button><button data-route="alerts">! <span>Traiter les alertes</span> →</button>':S.user.role==='team_lead'?'<button data-route="tours">◷ <span>Mes tournées</span> →</button><button data-route="tracking">＋ <span>Saisir une récolte</span> →</button>':S.user.role==='logistics_manager'?'<button data-route="resources">♙ <span>Gérer les ressources</span> →</button><button data-route="calendar">▦ <span>Calendrier de disponibilité</span> →</button>':S.user.role==='mill_manager'?'<button data-route="mill">◉ <span>Réceptions du pressoir</span> →</button>':'<button data-route="accounts">♙ <span>Gérer les adhésions</span> →</button><button data-route="settings">⚙ <span>Paramètres</span> →</button>')+'</div></article><article class="panel accent-panel"><div class="eyebrow">UN COUP DE MAIN ?</div><h2>Un doute sur la prochaine étape ?</h2><p>L’assistant OliveConnect peut expliquer les parcours et les outils disponibles.</p><button class="btn light" data-route="help">Poser une question →</button></article></div>';
    const performancePanel=performance?'<section class="performance-panel" aria-labelledby="performance-title"><div class="performance-heading"><div><div class="eyebrow">SUIVI DES PERFORMANCES</div><h2 id="performance-title">La campagne, en chiffres</h2><p>Rendement par hectare, délai des tournées et taux de remplissage des bennes.</p></div><div class="performance-actions"><label>Période<select id="performance-period"><option value="season" selected>Campagne en cours</option><option value="month">30 derniers jours</option><option value="all">Toutes les données</option></select></label><button class="btn small" data-action="xml-export" data-period="season">Exporter le bilan XML</button></div></div><div id="performance-content">'+performanceMarkup(performance)+'</div></section>':'';
    return section('Tableau de bord','Une vue d’ensemble adaptée à votre rôle dans la coopérative.',performancePanel+base+detail);
  }
  function performanceMarkup(data){
    if(!data?.has_data)return '<div class="performance-empty"><span>◌</span><b>Aucune donnée sur cette période</b><small>Les indicateurs apparaîtront après la saisie de récoltes et la clôture de tournées.</small></div>';
    const yieldText=data.yield_kg_ha==null?'—':num(Math.round(data.yield_kg_ha))+' kg/ha';
    const delayText=data.average_delay_hours==null?'—':Number(data.average_delay_hours).toLocaleString('fr-FR',{maximumFractionDigits:1})+' h';
    const fillText=data.bin_fill_percent==null?'—':Number(data.bin_fill_percent).toLocaleString('fr-FR',{maximumFractionDigits:1})+'%';
    const max=Math.max(1,...(data.weekly||[]).map(x=>Number(x.harvested_kg)||0));
    const bars=(data.weekly||[]).map(x=>'<div class="performance-bar-col"><span>'+num(Math.round(x.harvested_kg))+' kg</span><i style="height:'+Math.max(4,(x.harvested_kg/max)*100)+'%"></i><small>'+frdate(x.week_start)+'</small></div>').join('');
    return '<div class="performance-stats"><article><span class="perf-icon">↗</span><small>RENDEMENT MOYEN</small><b>'+yieldText+'</b><em>'+num(data.orchards_measured)+' verger(s) mesuré(s)</em></article><article><span class="perf-icon">◷</span><small>DÉLAI DE TOURNÉE</small><b>'+delayText+'</b><em>'+num(data.completed_tours)+' tournée(s) terminée(s)</em></article><article><span class="perf-icon">◉</span><small>REMPLISSAGE DES BENNES</small><b>'+fillText+'</b><em>'+num(data.bins_measured)+' chargement(s) mesuré(s)</em></article></div><div class="performance-chart"><div class="performance-chart-heading"><div><b>Quantités récoltées</b><small>'+num(Math.round(data.harvested_kg))+' kg · '+esc(data.start_date?frdate(data.start_date)+' – ':'')+frdate(data.end_date)+'</small></div><span>kg / semaine</span></div><div class="performance-bars" role="img" aria-label="Quantités de récoltes enregistrées par semaine">'+bars+'</div></div>';
  }
  async function loadPerformancePanel(period){
    const target=$('#performance-content');if(!target)return;target.innerHTML='<div class="performance-empty"><span class="loading"><span></span></span><b>Calcul des indicateurs…</b></div>';
    try{target.innerHTML=performanceMarkup(await get('/api/performance?period='+encodeURIComponent(period)))}catch(e){target.innerHTML='<div class="performance-empty"><b>'+esc(e.message)+'</b></div>'}
  }
  async function orchardsView() {
    const data=await get(S.user?.role==='farmer'?'/api/orchards/mine':'/api/orchards'), rows=data.map(o=>tr(['<b>'+esc(o.name)+'</b><small>'+esc(o.owner_name||'Mon exploitation')+'</small>',esc(o.variety||'—'),num(o.area_ha)+' ha',o.maturity_score==null?'Non mesurée':Math.round(o.maturity_score*100)+'%',badge(o.status),'<button class="text-link" data-action="orchard-status" data-id="'+o.id+'" data-status="'+esc(o.status==='attention'?'available':'attention')+'">Modifier le suivi</button>']));
    const body=S.user?.role==='farmer'?form('Ajouter un verger',input('Nom du verger','name','text',{required:true})+input('Latitude','latitude','number',{required:true,step:'0.000001',value:'34.7406'})+input('Longitude','longitude','number',{required:true,step:'0.000001',value:'10.7603'})+input('Surface (ha)','area_ha','number',{required:true,min:'.01',step:'.01'})+input('Variété principale','variety','text',{required:true})+input('Nombre d’arbres','tree_count','number',{value:'0'})+input('Code de parcelle','plot_code')+'<label class="check-field"><input type="checkbox" name="publicly_visible" value="true"> Montrer sur la carte publique</label>','Créer le verger'):'<div class="notice">La gestion des vergers est réservée aux agriculteurs. Les emplacements publics restent visibles sur la carte.</div>';
    return section('Vergers','Parcelles, surface et état de maturité.', '<div class="panel">'+table(['Verger / agriculteur','Variété','Surface','Maturité','État','Action'],rows)+'</div><div class="content-gap">'+body+'</div>');
  }
  async function harvestsView() {
    const d=await get('/api/harvests'), role=S.user.role, orchards=role==='farmer'?await get('/api/orchards/mine'):[], leads=(role==='collection_manager'||role==='admin')?await get('/api/staff?role=team_lead'):[];
    const rows=d.map(h=>{
      const editable=role==='farmer'&&['pending_review','approved','scheduled'].includes(h.status)&&!['in_progress','completed'].includes(h.tour_status);
      const action=role==='collection_manager'||role==='admin'? (h.status==='pending_review'?'<button class="btn small primary" data-action="decision" data-id="'+h.id+'" data-decision="approved">Valider</button> <button class="btn small danger" data-action="decision" data-id="'+h.id+'" data-decision="rejected">Refuser</button>':'—') : editable?'<div class="harvest-actions"><button class="text-link" data-action="edit-harvest" data-id="'+h.id+'" data-date="'+esc(h.desired_date)+'" data-kg="'+esc(h.estimated_kg)+'">Modifier</button><button class="text-link danger-link" data-action="cancel-harvest" data-id="'+h.id+'">Annuler</button></div>':'—';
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
    const d=await get('/api/resources'), manager=['logistics_manager','admin'].includes(S.user.role);
    S.resourceRecords=d;
    const kindName={worker:'Ouvrier',tractor:'Tracteur',bin:'Benne',equipment:'Matériel'};
    const detail=r=>r.kind==='worker'?(r.specialty||'Compétence à préciser')+(r.availability_start?' · '+frdate(r.availability_start)+' – '+frdate(r.availability_end):''):r.kind==='tractor'?(r.plate||'Immatriculation à préciser'):r.kind==='bin'?num(r.capacity_kg)+' kg':'Quantité · '+num(r.quantity);
    const rows=d.map(r=>tr(['<b>'+esc(r.code)+'</b><small>'+esc(detail(r))+'</small>','<b>'+esc(r.name)+'</b><small>'+esc(r.notes||'')+'</small>',esc(kindName[r.kind]||r.kind),r.kind==='bin'?num(r.capacity_kg)+' kg':num(r.quantity),badge(r.state),manager?'<div class="resource-row-actions"><button class="text-link" data-action="edit-resource" data-id="'+r.id+'">Modifier</button><button class="text-link danger-link" data-action="delete-resource" data-id="'+r.id+'" data-name="'+esc(r.name)+'">Retirer</button></div>':'—']));
    const fields=select('Type de ressource','kind',[['worker','Ouvrier'],['tractor','Tracteur'],['bin','Benne'],['equipment','Matériel']])+input('Code unique','code','text',{required:true})+input('Nom complet / désignation','name','text',{required:true})+input('Spécialité ou compétence','specialty')+input('Immatriculation','plate')+input('Capacité (kg)','capacity_kg','number',{min:'0',step:'.1',value:'0'})+input('Quantité en stock','quantity','number',{required:true,min:'1',step:'1',value:'1'})+select('État','state',[['available','Disponible'],['unavailable','Indisponible'],['maintenance','Maintenance']])+input('Disponible à partir du','availability_start','date')+input('Disponible jusqu’au','availability_end','date')+textarea('Notes','notes',false);
    const create=manager?'<div class="content-gap">'+form('Ajouter un ouvrier, véhicule, benne ou matériel',fields,'Ajouter la ressource')+'</div>':'';
    const exportButton=manager?'<button class="btn small" data-action="resource-export">Exporter les ressources XML (XSD)</button>':'';
    return section('Ressources','Gérez ouvriers, tracteurs, bennes et matériel; les suppressions de ressources déjà affectées sont protégées.', '<div class="panel"><div class="panel-head"><div><div class="eyebrow">PARC DE LA COOPÉRATIVE</div><h2>Ressources enregistrées</h2></div>'+exportButton+'</div>'+table(['Code / caractéristiques','Ressource','Type','Capacité / stock','État','Actions'],rows)+'</div>'+create);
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
    const weatherAccess=['farmer','collection_manager','team_lead','admin'].includes(S.user?.role);
    const filters='<label class="map-filter"><span>Statut de récolte</span><select id="map-filter-status" data-map-filter="status"><option value="all">Tous les statuts</option><option value="not_scheduled">Sans collecte</option><option value="pending_review">À examiner</option><option value="approved">Validée</option><option value="scheduled">Planifiée</option><option value="in_progress">En cours</option><option value="completed">Terminée</option></select></label><label class="map-filter"><span>Variété d’olive</span><select id="map-filter-variety" data-map-filter="variety"><option value="all">Toutes les variétés</option></select></label><label class="map-filter"><span>Maturité</span><select id="map-filter-maturity" data-map-filter="maturity"><option value="all">Tous les niveaux</option><option value="ready">Prête selon le seuil</option><option value="not-ready">Sous le seuil</option><option value="unknown">Non mesurée</option></select></label>';
    const layers='<section class="map-control-card map-layer-controls"><div class="eyebrow">LÉGENDE MATURITÉ</div><div class="maturity-legend"><span><i class="maturity-dot unmeasured"></i>Non mesurée</span><span><i class="maturity-dot growing"></i>En croissance</span><span><i class="maturity-dot approaching"></i>Approche du seuil</span><span><i class="maturity-dot ready"></i>Prête à récolter</span></div>'+(weatherAccess?'<button type="button" class="map-layer" data-action="map-layer" data-layer="weather"><span class="layer-symbol weather-symbol">☂</span><span><b>Météo</b><small>Dernière mesure importée en XML</small></span><i>✓</i></button>':'')+'</section>';
    const detail='<article id="map-detail" class="map-detail"><div class="map-detail-empty"><span class="map-detail-icon">⌖</span><b>Choisissez une parcelle</b><small>Sa maturité, sa variété et le statut de récolte s’afficheront ici.</small></div></article>';
    const html='<div class="map-intro-strip"><span class="map-live-dot"></span><div><b>La campagne, vue du terrain</b><small>Limites réelles des parcelles · couleur calculée sur la maturité mesurée</small></div><span id="map-count" class="map-count-pill">Chargement…</span></div><div class="map-workbench"><aside class="map-sidebar"><section class="map-control-card"><div class="map-sidebar-title"><div><div class="eyebrow">EXPLORER</div><h2>Filtrer la carte</h2></div><button class="text-link" data-action="map-reset">Tout effacer</button></div>'+filters+'</section>'+layers+detail+'<section class="map-orchards-panel"><div class="map-list-heading"><div><div class="eyebrow">EXPLOITATIONS</div><h2>Vergers visibles</h2></div></div><div id="map-list" class="map-list" aria-live="polite"></div></section></aside><section class="map-main-panel"><div class="map-main-toolbar"><div class="map-region-label"><span class="map-region-icon">⌖</span><span><b>Territoire de Sfax</b><small id="map-basemap-label">Satellite · Esri World Imagery</small></span></div><div class="map-toolbar-actions"><div class="map-base-switch" role="group" aria-label="Fond cartographique"><button type="button" class="active" data-action="map-base" data-base="satellite">Satellite</button><button type="button" data-action="map-base" data-base="street">Plan</button></div><button type="button" class="map-home-control" data-action="map-home" aria-label="Recentrer la carte">⌖</button></div></div><div id="map" class="map-canvas" role="application" aria-label="Carte satellite interactive des vergers"></div><div id="map-draw-toolbar" class="map-draw-toolbar" hidden></div><div class="map-footer-line"><span class="map-live-dot"></span><span id="map-feedback" aria-live="polite">Choisissez un verger ou une parcelle sur la carte.</span><span id="map-attribution" class="map-attribution">Sources: Esri, Maxar, Earthstar Geographics, and the GIS User Community</span></div></section></div>';
    return section('Carte des vergers','Chaque parcelle prend la couleur de sa maturité. Touchez sa limite pour voir sa variété et l’état de la récolte.',html);
  }
  async function notificationsView() {
    const d=await get('/api/notifications');
    const rows=d.map(n=>tr([n.read_at?'':'<span class="unread-dot"></span>', '<b>'+esc(n.title)+'</b><small>'+esc(n.body)+'</small>',frdate(n.created_at?.slice(0,10)),n.read_at?'Lu':'<button class="text-link" data-action="read-notification" data-id="'+n.id+'">Marquer comme lu</button>']));
    return section('Notifications','Les messages utiles de votre activité coopérative.','<div class="panel">'+table(['','Message','Date','État'],rows)+'</div>');
  }


  async function accountsView() {
    const [users,requests]=await Promise.all([get('/api/users'),get('/api/registration-requests')]);
    const urows=users.map(x=>tr([esc(x.name),esc(x.email),esc(ROLES[x.role]||x.role),x.active?'Actif':'Désactivé',frdate(x.created_at?.slice(0,10)),Number(x.id)===Number(S.user.id)?'<span class="muted">Compte actuel</span>':'<button class="text-link" data-action="edit-user" data-id="'+x.id+'">Gérer les droits</button>']));
    const rrows=requests.map(x=>tr(['<b>'+esc(x.name)+'</b><small>'+esc(x.email)+' · '+esc(x.phone||'—')+'</small>',esc(x.orchard_summary),badge(x.status),x.status==='pending'?'<button class="btn small primary" data-action="approve" data-id="'+x.id+'">Approuver</button> <button class="btn small danger" data-action="reject" data-id="'+x.id+'">Refuser</button>':'—']));
    const pendingCount=requests.filter(x=>x.status==='pending').length;
    const usersForm=form('Créer un compte équipe',input('Nom complet','name','text',{required:true})+input('Adresse e-mail','email','email',{required:true})+input('Mot de passe (12 caractères minimum)','password','password',{required:true})+select('Rôle','role',[['collection_manager',ROLES.collection_manager],['team_lead',ROLES.team_lead],['logistics_manager',ROLES.logistics_manager],['mill_manager',ROLES.mill_manager],['admin',ROLES.admin]]),'Créer le compte');
    return section('Validation des comptes','Examinez les adhésions, créez les comptes équipe et gérez les rôles et accès.','<div class="account-review-banner"><span class="review-count">'+pendingCount+'</span><div><b>'+pendingCount+' demande'+(pendingCount===1?'':'s')+' en attente</b><small>Les nouveaux comptes agriculteurs sont activés uniquement après votre approbation.</small></div></div><div class="panel"><div class="panel-head"><div><div class="eyebrow">ESPACE ADMINISTRATEUR</div><h2>Demandes d’adhésion</h2></div></div>'+table(['Candidat et contact','Exploitation / vergers','État','Décision'],rrows)+'</div><div class="content-gap">'+usersForm+'</div><div class="content-gap panel"><h2>Comptes et droits</h2>'+table(['Nom','E-mail','Rôle','État','Créé le','Accès'],urows)+'</div>');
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
    const visitorGuides='<details open><summary>Que puis-je faire sans compte ?</summary><p>Vous pouvez consulter les informations de la coopérative et la carte des vergers publics, ou poser une question à l’aide en ligne.</p></details><details><summary>Comment demander l’adhésion ?</summary><p>Envoyez vos coordonnées et une présentation de votre exploitation depuis « Demander l’adhésion ». Votre demande reste en attente jusqu’à l’examen de l’administrateur.</p></details><details><summary>Comment me connecter après validation ?</summary><p>Utilisez « Se connecter » avec l’adresse et le mot de passe communiqués lors de l’activation de votre compte agriculteur.</p></details>';
    const memberGuides='<details open><summary>Je veux déclarer une récolte</summary><p>Ouvrez <b>Récoltes</b>, choisissez votre verger, indiquez une date et un volume estimé. La demande apparaît au responsable de collecte pour examen.</p></details><details><summary>Je veux planifier une tournée</summary><p>Validez d’abord les demandes admissibles, puis affectez les ressources dans Tournées.</p></details><details><summary>Je dois signaler un problème</summary><p>Dans Alertes, sélectionnez le verger et décrivez le problème. Le responsable de collecte reçoit une notification.</p></details><details><summary>Je veux vérifier la maturité</summary><p>Une tournée affiche un avertissement si la maturité est sous le seuil configuré. Un responsable peut confirmer une exception.</p></details>';
    const guides=S.user?memberGuides:visitorGuides;
    return section('Centre d’aide',S.user?'Guides adaptés à votre profil et aide en ligne.':'Aide en ligne ouverte aux visiteurs, sans compte.','<div class="help-layout"><section class="panel help-guides"><div class="eyebrow">PARCOURS RAPIDES</div><h2>'+(S.user?'Comment puis-je vous aider ?':'Visiteur · commencer ici')+'</h2>'+guides+'<div class="notice">Les guides écrits restent disponibles même si l’assistant en ligne est momentanément indisponible. Ne saisissez aucun mot de passe ni renseignement personnel dans le chat.</div></section><section class="panel chat-panel"><div class="chat-head"><div><div class="eyebrow">ASSISTANT OLIVECONNECT</div><h2>Une question ?</h2></div><button class="text-link" data-action="chat-clear">Nouvelle discussion</button></div><div id="chat-messages" class="chat-messages" aria-live="polite"><div class="chat-msg assistant">Bonjour ! Je peux vous guider dans l’application et expliquer les parcours de la coopérative.</div></div><form id="chat-form" class="chat-form"><textarea id="chat-input" name="message" maxlength="3000" placeholder="Écrivez votre question…" aria-label="Votre question" required></textarea><button class="btn primary" type="submit">Envoyer <span>↑</span></button></form><p class="muted chat-hint">Aide en ligne · disponible avec ou sans compte.</p></section></div>');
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
      const places=await get('/api/map'); S.mapPlaces=places; S.selectedMapId=null; S.selectedPlotId=null; S.mapMarkers={}; S.mapShapes={};
      const varieties=[...new Set(places.map(p=>p.variety).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'fr'));
      const varietySelect=$('#map-filter-variety'); if(varietySelect)varietySelect.innerHTML='<option value="all">Toutes les variétés</option>'+varieties.map(v=>'<option value="'+esc(v)+'">'+esc(v)+'</option>').join('');
      if(!window.L){host.innerHTML='<div class="map-fallback"><span class="map-fallback-icon">⌖</span><b>Fond cartographique indisponible</b><span>La liste reste consultable et filtrable ci-dessous.</span></div>';renderMapList();return}
      const map=L.map(host,{zoomControl:false,scrollWheelZoom:true}).setView([34.74,10.76],10);
      L.control.zoom({position:'topright'}).addTo(map);
      const satellite=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',{maxZoom:19,attribution:'Sources: Esri, Maxar, Earthstar Geographics, and the GIS User Community'});
      const street=L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© OpenStreetMap contributors'});
      S.mapBaseTiles={satellite,street};S.mapBase='satellite';satellite.addTo(map);
      [satellite,street].forEach(tile=>tile.on('tileerror',()=>{const note=$('#map-feedback');if(note)note.textContent='Le fond satellite ne répond pas. Essayez le plan; la liste reste accessible.'}));
      S.map=map;
      const coords=[];
      places.forEach(p=>{
        const shapes=[];
        (p.plots||[]).forEach(plot=>{
          if(!Array.isArray(plot.boundary)||plot.boundary.length<3)return;
          const layer=L.polygon(plot.boundary,{...mapShapeStyle(p,plot),smoothFactor:0.7}).addTo(map);
          layer.bindTooltip(esc(plot.code)+' · '+(p.maturity_score==null?'—':Math.round(Number(p.maturity_score)*100)+'%'),{permanent:true,direction:'center',className:'parcel-label',opacity:.95});
          layer.on('click',()=>selectMapPlot(p.id,plot.id));shapes.push({plotId:plot.id,layer});
          plot.boundary.forEach(point=>coords.push(point));
        });
        S.mapShapes[p.id]=shapes;
        const hasUnmappedPlot=(p.plots||[]).some(plot=>!Array.isArray(plot.boundary)||plot.boundary.length<3);
        if(p.latitude!=null&&p.longitude!=null&&(!shapes.length||hasUnmappedPlot)){
          const marker=L.marker([p.latitude,p.longitude],{icon:mapMarkerIcon(p),title:p.name,alt:'Verger '+p.name,keyboard:true}).addTo(map);
          marker.on('click',()=>selectMapOrchard(p.id,false));S.mapMarkers[p.id]=marker;coords.push([p.latitude,p.longitude]);
        }
      });
      map.on('click',e=>{if(!S.mapDraw.plotId)return;S.mapDraw.points.push([Number(e.latlng.lat.toFixed(7)),Number(e.latlng.lng.toFixed(7))]);refreshMapDrawing()});
      if(coords.length>1)map.fitBounds(coords,{padding:[48,48],maxZoom:16});else if(coords.length===1)map.setView(coords[0],15);
      renderMapList();filterMapPlaces();
    }catch(e){host.innerHTML='<div class="map-fallback">'+esc(e.message)+'</div>'}
  }

  function mapHarvestStatus(p){return statusLabel[p.harvest_status]||'Aucune collecte'}
  function mapMaturityColor(p){
    if(p.maturity_score==null)return '#aeb9a7';
    const score=Number(p.maturity_score),threshold=Number(p.maturity_optimal??.72),ratio=threshold>0?score/threshold:score;
    if(ratio>=1)return '#ff8152';if(ratio>=.86)return '#efbf4f';if(ratio>=.62)return '#a7cd61';return '#41a676';
  }
  function mapShapeStyle(p,plot){
    const selected=String(S.selectedMapId)===String(p.id)&&String(S.selectedPlotId)===String(plot.id),readyColor=mapMaturityColor(p);
    return {color:selected?'#ffffff':readyColor,weight:selected?4:2,opacity:.98,fillColor:S.mapLayers.maturity?readyColor:'#b9c7ad',fillOpacity:selected ? .55 : .42,dashArray:p.maturity_score==null?'5 5':null};
  }
  function styleMapShape(shape,p){const plot=(p.plots||[]).find(x=>String(x.id)===String(shape.plotId));if(plot)shape.layer.setStyle(mapShapeStyle(p,plot))}
  function mapMarkerIcon(p){
    const status=['pending_review','approved','scheduled','in_progress','completed'].includes(p.harvest_status)?p.harvest_status:(p.status==='attention'?'attention':'not_scheduled');
    const maturity=p.maturity_score==null?'—':Math.round(Number(p.maturity_score)*100)+'%';
    const ready=p.maturity_score!=null&&Number(p.maturity_score)>=Number(p.maturity_optimal||.72);
    const selected=String(S.selectedMapId)===String(p.id)?' selected':'';
    const ring=S.mapLayers.maturity?(ready?' ready':''):' no-ring';
    const weather=S.mapLayers.weather&&p.weather_rain_mm!=null?'<span class="map-weather-chip">☂ '+esc(num(p.weather_rain_mm))+' mm</span>':'';
    return L.divIcon({className:'orchard-marker-wrap',iconSize:[44,48],iconAnchor:[22,24],html:'<span class="orchard-marker status-'+esc(status)+selected+ring+'"><span class="marker-pulse"></span><span class="marker-core">'+esc(maturity)+'</span><span class="marker-name">'+esc(p.name)+'</span>'+weather+'</span>'});
  }
  function mapFilteredPlaces(){
    const status=$('#map-filter-status')?.value||'all', variety=$('#map-filter-variety')?.value||'all', maturity=$('#map-filter-maturity')?.value||'all';
    return S.mapPlaces.filter(p=>{
      const pStatus=p.harvest_status||'not_scheduled';
      if(status!=='all'&&pStatus!==status)return false;
      if(variety!=='all'&&p.variety!==variety)return false;
      const has=p.maturity_score!=null, ready=has&&Number(p.maturity_score)>=Number(p.maturity_optimal??.72);
      if(maturity==='ready'&&!ready||maturity==='not-ready'&&(!has||ready)||maturity==='unknown'&&has)return false;
      return true;
    });
  }
  function renderMapList(){
    const list=$('#map-list'); if(!list)return;
    const visible=mapFilteredPlaces();
    list.innerHTML=visible.length?visible.map(p=>'<button type="button" class="map-result '+(String(S.selectedMapId)===String(p.id)?'selected':'')+'" data-action="focus-orchard" data-id="'+esc(p.id)+'"><span class="map-result-dot status-'+esc(p.harvest_status||'not_scheduled')+'"></span><span class="map-result-text"><b>'+esc(p.name)+'</b><small>'+esc(p.variety||'Variété non précisée')+' · '+esc(mapHarvestStatus(p))+'</small></span><span class="map-result-maturity">'+(p.maturity_score==null?'—':Math.round(Number(p.maturity_score)*100)+'%')+'</span><span class="map-result-arrow">↗</span></button>').join(''):'<div class="map-empty-state"><span>⌖</span><b>'+(S.mapPlaces.length?'Aucun verger ne correspond':'Aucun verger partagé pour le moment')+'</b><small>'+(S.mapPlaces.length?'Modifiez vos filtres pour revoir les résultats.':'Les vergers partagés apparaîtront ici après publication par la coopérative.')+'</small></div>';
  }
  function mapDetailMarkup(p,plot=null){
    if(!p)return '<div class="map-detail-empty"><span class="map-detail-icon">⌖</span><b>Choisissez un verger</b><small>Sa maturité, sa variété et le statut de sa récolte apparaîtront ici.</small></div>';
    plot=plot||(p.plots||[]).find(x=>String(x.id)===String(S.selectedPlotId))||null;
    const score=p.maturity_score==null?null:Math.round(Number(p.maturity_score)*100), optimum=Math.round(Number(p.maturity_optimal??.72)*100);
    const weather=S.mapLayers.weather?'<div class="map-weather-detail"><span>☂</span><div><b>'+(p.weather_rain_mm==null?'Aucune mesure météo importée':esc(num(p.weather_rain_mm))+' mm de pluie · '+esc(num(p.weather_temperature_c))+'°C')+'</b><small>'+(p.weather_observed_at?'Dernier relevé · '+esc(p.weather_observed_at.replace('T',' ').slice(0,16)):'Flux météo XML en attente')+'</small></div></div>':'';
    const canDraw=S.user?.role==='farmer'&&p.is_mine, selectedPlot=plot?'<div class="selected-plot-card"><div class="eyebrow">PARCELLE SÉLECTIONNÉE</div><b>'+esc(plot.code)+' · '+esc(plot.variety||p.variety||'Variété non précisée')+'</b><small>'+num(plot.area_ha)+' ha · '+num(plot.tree_count||0)+' oliviers · '+(Array.isArray(plot.boundary)&&plot.boundary.length>=3?'limite dessinée':'limite non renseignée')+'</small></div>':'';
    const drawTools=canDraw&&(p.plots||[]).length?'<div class="plot-edit-list"><div class="eyebrow">LIMITES DES PARCELLES</div>'+(p.plots||[]).map(x=>'<button type="button" class="plot-edit-button" data-action="draw-boundary" data-id="'+esc(x.id)+'" data-orchard="'+esc(p.id)+'"><span><b>'+esc(x.code)+'</b><small>'+(Array.isArray(x.boundary)&&x.boundary.length>=3?'Modifier la limite':'Tracer sur la carte')+'</small></span><i>↗</i></button>').join('')+'<small class="map-private-note">Les limites sont placées par vos soins; aucune frontière n’est inventée.</small></div>':'';
    return '<div class="map-detail-head"><div><div class="eyebrow">FICHE DU VERGER</div><h3>'+esc(p.name)+'</h3></div><span class="map-detail-orchard-mark">♧</span></div>'+selectedPlot+'<div class="map-status-line"><span class="map-result-dot status-'+esc(p.harvest_status||'not_scheduled')+'"></span><span><small>STATUT DE LA RÉCOLTE</small><b>'+esc(mapHarvestStatus(p))+'</b></span></div><div class="map-detail-grid"><div><small>VARIÉTÉ</small><b>'+esc(plot?.variety||p.variety||'Non précisée')+'</b></div><div><small>DATE SOUHAITÉE</small><b>'+esc(p.harvest_date?frdate(p.harvest_date):'—')+'</b></div><div><small>SUPERFICIE</small><b>'+num(plot?.area_ha??p.area_ha)+' ha</b></div><div><small>PARCELLES</small><b>'+num(p.plot_count||0)+'</b></div></div><div class="maturity-meter"><div class="maturity-meter-head"><span><small>MATURITÉ MESURÉE</small><b>'+(score==null?'Non mesurée':score+'%')+'</b></span><span><small>SEUIL '+(p.maturity_uses_variety_optimum?'VARIÉTAL':'COOPÉRATIF')+'</small><b>'+optimum+'%</b></span></div><div class="maturity-track"><i style="width:'+(score==null?0:Math.max(0,Math.min(100,score)))+'%;background:'+mapMaturityColor(p)+'"></i><em style="left:'+optimum+'%"></em></div><small>'+(p.maturity_observed_at?'Mesurée le '+esc(p.maturity_observed_at.replace('T',' ').slice(0,16)):'Aucune mesure de maturité reçue')+'</small></div>'+weather+drawTools;
  }
  function selectMapOrchard(id,center=true){
    const place=S.mapPlaces.find(p=>String(p.id)===String(id));if(!place)return;
    S.selectedMapId=place.id;S.selectedPlotId=null;
    const detail=$('#map-detail');if(detail)detail.innerHTML=mapDetailMarkup(place);
    const marker=S.mapMarkers[place.id];if(marker){marker.setIcon(mapMarkerIcon(place));if(center&&S.map)S.map.setView(marker.getLatLng(),15,{animate:true})}
    (S.mapShapes[place.id]||[]).forEach(shape=>styleMapShape(shape,place));
    const coordinates=(place.plots||[]).flatMap(plot=>plot.boundary||[]);if(center&&coordinates.length>0&&S.map)S.map.fitBounds(L.latLngBounds(coordinates),{padding:[80,80],maxZoom:17,animate:true});
    renderMapList();
    const note=$('#map-feedback');if(note)note.textContent='Fiche affichée · '+place.name;
  }
  function selectMapPlot(id,plotId){
    const place=S.mapPlaces.find(p=>String(p.id)===String(id)),plot=place?.plots?.find(x=>String(x.id)===String(plotId));if(!place||!plot)return;
    S.selectedMapId=place.id;S.selectedPlotId=plot.id;const detail=$('#map-detail');if(detail)detail.innerHTML=mapDetailMarkup(place,plot);
    (S.mapShapes[place.id]||[]).forEach(shape=>styleMapShape(shape,place));
    if(S.map&&plot.boundary?.length>=3)S.map.fitBounds(L.latLngBounds(plot.boundary),{padding:[90,90],maxZoom:19,animate:true});
    renderMapList();const note=$('#map-feedback');if(note)note.textContent='Parcelle '+plot.code+' · '+place.name;
  }
  function startMapDrawing(btn){
    if(!S.map||S.user?.role!=='farmer')return;
    const orchardId=btn.dataset.orchard,plotId=Number(btn.dataset.id);if(!S.mapPlaces.some(p=>String(p.id)===String(orchardId)&&p.is_mine))return;
    S.mapDraw={plotId,orchardId,points:[],preview:L.layerGroup().addTo(S.map),vertices:null};S.map.getContainer().classList.add('drawing-boundary');
    const bar=$('#map-draw-toolbar');if(bar){bar.hidden=false;refreshMapDrawing()}
    const note=$('#map-feedback');if(note)note.textContent='Mode tracé · cliquez sur la carte pour placer les sommets de la limite.';
  }
  function refreshMapDrawing(){
    const draw=S.mapDraw;if(!draw.preview||!S.map)return;draw.preview.clearLayers();const pts=draw.points;
    if(pts.length>=3)L.polygon(pts,{color:'#f7f8e7',weight:3,dashArray:'8 6',fillColor:'#b5de58',fillOpacity:.2,interactive:false}).addTo(draw.preview);
    else if(pts.length>=2)L.polyline(pts,{color:'#f7f8e7',weight:3,dashArray:'8 6',interactive:false}).addTo(draw.preview);
    pts.forEach((point,index)=>L.circleMarker(point,{radius:index===0?7:5,color:'#fff',weight:2,fillColor:'#a9d442',fillOpacity:1,interactive:false}).addTo(draw.preview));
    const bar=$('#map-draw-toolbar');if(bar)bar.innerHTML='<div class="map-draw-instructions"><span class="draw-crosshair">＋</span><span><b>Tracer la limite de la parcelle</b><small>'+pts.length+' sommet'+(pts.length===1?'':'s')+' placé'+(pts.length===1?'':'s')+' · cliquez sur le satellite pour continuer</small></span></div><div class="map-draw-actions"><button type="button" class="btn ghost" data-action="map-draw-undo" '+(!pts.length?'disabled':'')+'>Annuler le dernier point</button><button type="button" class="btn ghost" data-action="map-draw-cancel">Quitter</button><button type="button" class="btn primary" data-action="map-draw-save" '+(pts.length<3?'disabled':'')+'>Enregistrer la limite</button></div>';
  }
  function cancelMapDrawing(){
    if(S.mapDraw.preview&&S.map)S.map.removeLayer(S.mapDraw.preview);S.mapDraw={plotId:null,orchardId:null,points:[],preview:null,vertices:null};S.map?.getContainer().classList.remove('drawing-boundary');const bar=$('#map-draw-toolbar');if(bar){bar.hidden=true;bar.innerHTML=''}
  }
  async function saveMapDrawing(){
    if(!S.mapDraw.plotId||S.mapDraw.points.length<3)return;
    const {plotId,orchardId,points}=S.mapDraw;try{await patch('/api/plots/'+encodeURIComponent(plotId)+'/boundary',{points});cancelMapDrawing();S.cache={};S.route='map';await render();toast('Limite de parcelle enregistrée.')}catch(e){notifyError(e)}
  }
  function filterMapPlaces(){
    const visible=mapFilteredPlaces(), allowed=new Set(visible.map(p=>String(p.id)));
    Object.entries(S.mapMarkers).forEach(([id,marker])=>{const show=allowed.has(String(id));marker.setOpacity(show?1:0);const el=marker.getElement();if(el)el.style.display=show?'':'none'});
    Object.entries(S.mapShapes).forEach(([id,shapes])=>shapes.forEach(shape=>{const show=allowed.has(String(id));if(show&&!S.map.hasLayer(shape.layer))shape.layer.addTo(S.map);else if(!show&&S.map.hasLayer(shape.layer))S.map.removeLayer(shape.layer)}));
    const count=$('#map-count');if(count)count.textContent=visible.length+' / '+S.mapPlaces.length+' verger'+(S.mapPlaces.length===1?'':'s');
    renderMapList();
  }


  async function submitForm(f) {
    if(f.id==='harvest-edit-form'){
      const d=formData(f);await patch('/api/harvests/'+encodeURIComponent(d.id),{desired_date:d.desired_date,estimated_kg:Number(d.estimated_kg)});finish('Collecte modifiée. Le responsable de collecte a été notifié.');return;
    }
    if(f.id==='resource-edit-form'){
      const d=formData(f);['quantity','capacity_kg'].forEach(k=>d[k]=Number(d[k]));await patch('/api/resources/'+encodeURIComponent(d.id),d);finish('Ressource modifiée.');return;
    }
      if(f.id==='user-edit-form'){
        const d=formData(f);await patch('/api/users/'+encodeURIComponent(d.id),{role:d.role,active:d.active==='true'});finish('Rôle et accès du compte mis à jour.');return;
      }
    if(f.id==='chat-form'){await sendChat();return}
    const d=formData(f);
    for(const k of Object.keys(d)) {
      if(d[k]==='')delete d[k];
      else if(d[k]==='true')d[k]=true;
      else if(d[k]==='false')d[k]=false;
    }
    if(f.id==='registration-review-form') {
      const result={id:Number(d.id),decision:d.decision,note:d.note||''};if(d.password)result.password=d.password;
      await patch('/api/registration-requests/review',result);$('#dialog-root').innerHTML='';finish(result.decision==='approved'?'Compte agriculteur activé.':'Demande refusée.');return;
    }
    if(S.route==='login') {
      await post('/api/auth/login',d); await refreshSession(); finish('Connexion réussie.','dashboard');return;
    }
    if(S.route==='register') {
      S.registrationResult=await post('/api/registration-requests',d); f.reset();render();toast('Demande enregistrée · en attente de validation.');return;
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
  function openRegistrationReview(btn) {
    const decision=btn.dataset.action==='approve'?'approved':'rejected',root=$('#dialog-root');
    const title=decision==='approved'?'Valider l’adhésion':'Refuser la demande';
    const explanation=decision==='approved'?'L’approbation crée un compte agriculteur actif. Choisissez un mot de passe initial et communiquez-le au membre par le canal de la coopérative.':'Précisez le motif afin que la décision soit traçable dans le dossier.';
    const field=decision==='approved'?'<label class="wide">Mot de passe initial (12 caractères minimum)<input name="password" type="password" minlength="12" autocomplete="new-password" required></label>':textarea('Motif du refus','note');
    root.innerHTML='<div class="dialog-backdrop"><section class="review-dialog" role="dialog" aria-modal="true" aria-labelledby="review-title"><div class="dialog-head"><div><div class="eyebrow">COMPTES & ADHÉSIONS</div><h2 id="review-title">'+title+'</h2></div><button class="dialog-close" data-action="close-review" aria-label="Fermer">×</button></div><p>'+explanation+'</p><form class="panel-form" id="registration-review-form"><input type="hidden" name="id" value="'+esc(btn.dataset.id)+'"><input type="hidden" name="decision" value="'+decision+'"><div class="form-grid">'+field+'</div><div class="form-actions"><button type="button" class="btn ghost" data-action="close-review">Annuler</button><button type="submit" class="btn '+(decision==='approved'?'primary':'danger')+'">'+title+'</button></div></form></section></div>';
  }
  function openHarvestEditor(btn){
    const root=$('#dialog-root');
    root.innerHTML='<div class="dialog-backdrop"><section class="review-dialog" role="dialog" aria-modal="true" aria-labelledby="harvest-edit-title"><div class="dialog-head"><div><div class="eyebrow">MODIFICATION · COLLECTE #'+esc(btn.dataset.id)+'</div><h2 id="harvest-edit-title">Modifier la collecte</h2></div><button class="dialog-close" data-action="close-harvest-editor" aria-label="Fermer">×</button></div><p>La date et la quantité peuvent être modifiées tant que la tournée n’a pas démarré. Le responsable de collecte sera notifié.</p><form class="panel-form" id="harvest-edit-form"><input type="hidden" name="id" value="'+esc(btn.dataset.id)+'"><div class="form-grid"><label>Date souhaitée<input name="desired_date" type="date" value="'+esc(btn.dataset.date)+'" min="'+today()+'" required></label><label>Quantité estimée (kg)<input name="estimated_kg" type="number" min="1" step="1" value="'+esc(btn.dataset.kg)+'" required></label></div><div class="form-actions"><button type="button" class="btn ghost" data-action="close-harvest-editor">Annuler</button><button type="submit" class="btn primary">Enregistrer les modifications</button></div></form></section></div>';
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
  async function exportXml(period='season') {
    try {
      const r=await post('/api/xml/export/report',{period}), pre=$('#xml-result');
      pre.hidden=false;pre.textContent=r.xml;
      const blob=new Blob([r.xml],{type:'application/xml;charset=utf-8'}), url=URL.createObjectURL(blob), a=document.createElement('a');
      a.href=url;a.download=r.filename;a.click();URL.revokeObjectURL(url);toast('Rapport XML généré et téléchargé.');
    }catch(e){notifyError(e)}
  }
  async function openUserEditor(btn){
    try{
      const users=await get('/api/users'),u=users.find(x=>String(x.id)===String(btn.dataset.id));
      if(!u){toast('Compte introuvable.',true);return}
      const roles=Object.entries(ROLES).map(([key,label])=>'<option value="'+esc(key)+'" '+(u.role===key?'selected':'')+'>'+esc(label)+'</option>').join('');
      const activeOptions=[['true','Actif'],['false','Désactivé']].map(([key,label])=>'<option value="'+key+'" '+(Boolean(u.active)===(key==='true')?'selected':'')+'>'+label+'</option>').join('');
      $('#dialog-root').innerHTML='<div class="dialog-backdrop"><section class="review-dialog resource-editor" role="dialog" aria-modal="true" aria-labelledby="user-edit-title"><div class="dialog-head"><div><div class="eyebrow">COMPTE · '+esc(u.email)+'</div><h2 id="user-edit-title">Rôle et accès</h2></div><button class="dialog-close" data-action="close-user-editor" aria-label="Fermer">×</button></div><form class="panel-form" id="user-edit-form"><input type="hidden" name="id" value="'+u.id+'"><div class="form-grid"><label>Profil<select name="role" required>'+roles+'</select></label><label>Accès au compte<select name="active" required>'+activeOptions+'</select></label></div><p class="muted">Le compte sera déconnecté après modification pour appliquer immédiatement ses nouveaux droits.</p><div class="form-actions"><button type="button" class="btn ghost" data-action="close-user-editor">Annuler</button><button type="submit" class="btn primary">Enregistrer</button></div></form></section></div>';
    }catch(e){notifyError(e)}
  }
  async function toggleResource(btn) {
    const state=btn.dataset.state;
    try{await patch('/api/resources/'+btn.dataset.id,{name:btn.dataset.name,state,quantity:Number(btn.dataset.qty),capacity_kg:Number(btn.dataset.cap),active:true});finish('Disponibilité mise à jour.')}
    catch(e){notifyError(e)}
  }
  function openResourceEditor(btn){
    const r=S.resourceRecords.find(x=>String(x.id)===String(btn.dataset.id));if(!r){toast('Ressource introuvable.',true);return}
    const field=(label,name,type,value,required=false,extra='')=>'<label>'+label+'<input name="'+name+'" type="'+type+'" value="'+esc(value??'')+'" '+(required?'required ':'')+extra+'></label>';
    const state='<label>État<select name="state" required>'+[['available','Disponible'],['unavailable','Indisponible'],['maintenance','Maintenance']].map(x=>'<option value="'+x[0]+'" '+(r.state===x[0]?'selected':'')+'>'+x[1]+'</option>').join('')+'</select></label>';
    const root=$('#dialog-root');
    root.innerHTML='<div class="dialog-backdrop"><section class="review-dialog resource-editor" role="dialog" aria-modal="true" aria-labelledby="resource-edit-title"><div class="dialog-head"><div><div class="eyebrow">RESSOURCES · '+esc(r.code)+'</div><h2 id="resource-edit-title">Modifier '+esc(r.name)+'</h2></div><button class="dialog-close" data-action="close-resource-editor" aria-label="Fermer">×</button></div><form class="panel-form" id="resource-edit-form"><input type="hidden" name="id" value="'+r.id+'"><input type="hidden" name="kind" value="'+esc(r.kind)+'"><div class="form-grid">'+field('Nom complet / désignation','name','text',r.name,true)+'<label>Code<input value="'+esc(r.code)+'" disabled></label>'+field('Spécialité ou compétence','specialty','text',r.specialty)+field('Immatriculation','plate','text',r.plate)+field('Capacité (kg)','capacity_kg','number',r.capacity_kg,false,'min="0" step=".1"')+field('Quantité en stock','quantity','number',r.quantity,true,'min="1" step="1"')+state+field('Disponible à partir du','availability_start','date',r.availability_start)+field('Disponible jusqu’au','availability_end','date',r.availability_end)+'<label class="wide">Notes<textarea name="notes">'+esc(r.notes||'')+'</textarea></label></div><div class="form-actions"><button type="button" class="btn ghost" data-action="close-resource-editor">Annuler</button><button type="submit" class="btn primary">Enregistrer</button></div></form></section></div>';
  }
  async function deleteResource(btn){
    if(!confirm('Retirer « '+btn.dataset.name+' » ? Les ressources liées à une tournée ou une réception sont protégées.'))return;
    try{await del('/api/resources/'+encodeURIComponent(btn.dataset.id));finish('Ressource retirée du parc.')}catch(e){notifyError(e)}
  }
  async function exportResourcesXml(){
    try{
      const r=await post('/api/xml/export/resources',{}),blob=new Blob([r.xml],{type:'application/xml;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');
      a.href=url;a.download=r.filename;a.click();URL.revokeObjectURL(url);toast('Export XML des ressources validé par XSD.');
    }catch(e){notifyError(e)}
  }
  async function start() {
    try{await refreshSession()}catch{S.user=null;S.csrf='';S.demo=false}
    const requested=location.hash.slice(1)||'home';
    S.route=routeForCurrentUser(requested);
    if(S.route!==requested)history.replaceState({route:S.route},'','#'+S.route);
    render();
  }
  start();
})();
