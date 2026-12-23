export function setupTrips(auth, labels) {
  const $ = id => document.getElementById(id);
  const from = $('trip-from'), to = $('trip-to'), mode = $('draw-mode');
  const days = ['Lu','Ma','Mi','Ju','Vi','Sá','Do'];
  let places = [], trips = [], via = [], placeId, tripId, map, layer, timer, epoch = 0;
  const message = (text, error=false) => {
    $('trip-msg').textContent = text;
    $('trip-msg').dataset.error = error;
    if (error) $('trip-msg').scrollIntoView({block:'nearest'});
  };
  const safe = fn => async event => {
    event?.preventDefault();
    const current = epoch;
    try { await fn(); } catch (e) { if (current === epoch) message(e.message, true); }
  };
  async function api(path, method='GET', data) {
    const current = epoch;
    const response = await fetch('/v1/'+path, {method, headers:{...auth(),'Content-Type':'application/json'},
      body: JSON.stringify(data), cache:'no-store'});
    const value = await response.json();
    if (current !== epoch) throw Error('Sesión cerrada');
    if (!response.ok) throw Error(value.detail || 'No se pudo completar la operación');
    return value;
  }
  function option(box, text, value, checked=false) {
    const label = document.createElement('label'), input = document.createElement('input');
    input.type = 'checkbox'; input.value = value; input.defaultChecked = checked;
    label.append(input, ' '+text); $(box).append(label);
  }
  days.forEach((day,i)=>option('week', day, i+1, i<5));
  Object.entries(labels).forEach(([key,text])=>option('trip-types', text, key));
  const selected = id => Array.from($(id).querySelectorAll('input:checked'), x=>x.value);
  const place = id => places.find(p=>p.id===id);
  const point = p => [p.lat,p.lon];
  function draw(fit=false) {
    $('point-count').textContent = via.length+' puntos intermedios de 100';
    $('trip-hits').replaceChildren();
    if (!layer) return;
    layer.clearLayers();
    const path = [place(from.value), ...via, place(to.value)].filter(Boolean).map(point);
    if (path.length) {
      const line = L.polyline(path, {color:'#09665f',weight:5}).addTo(layer);
      path.forEach((p,i)=>L.circleMarker(p,{radius:5,color:'#09665f',fillColor:'white',fillOpacity:1})
        .bindTooltip(String(i+1)).addTo(layer));
      if (fit) map.fitBounds(line.getBounds(), {padding:[25,25],maxZoom:16});
    }
    if ($('place-lat').value && $('place-lon').value)
      L.marker([+$('place-lat').value,+$('place-lon').value]).addTo(layer);
  }
  function initMap() {
    if (!window.L) { $('route-map').textContent='Mapa sin conexión. Puedes ingresar coordenadas.'; return; }
    if (!map) {
      map = L.map('route-map').setView([-.1873,-78.4872],13);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
        {attribution:'© OpenStreetMap contributors'}).addTo(map);
      layer = L.layerGroup().addTo(map);
      map.on('click', ({latlng:p})=>{
        if (mode.value==='via') {
          if (via.length>=100) return message('El recorrido admite hasta 100 puntos.',true);
          via.push({lat:p.lat,lon:p.lng});
        } else {
          $('place-lat').value=p.lat.toFixed(6); $('place-lon').value=p.lng.toFixed(6);
        }
        draw();
      });
    }
    map.invalidateSize();
  }
  from.onchange = to.onchange = ()=>draw(true);
  $('undo-point').onclick = ()=>{ via.pop(); draw(); };
  $('reverse-route').onclick = ()=>{
    [from.value,to.value]=[to.value,from.value]; via.reverse(); tripId=null;
    $('trip-name').value=($('trip-name').value+' · Regreso').slice(0,70);
    $('trip-heading').textContent='Nuevo viaje de regreso'; draw(true);
  };
  function row(parent, text, actions={}) {
    const div=document.createElement('div');
    div.className='trip-row'; div.textContent=text;
    div.append(document.createElement('br'));
    for (const [label,fn] of Object.entries(actions)) {
      const button=document.createElement('button');
      button.type='button'; button.textContent=label;
      button.className=label==='Eliminar'?'remove':'minor';
      button.onclick=safe(fn); div.append(button);
    }
    $(parent).append(div);
  }
  const remove = (type,item)=>async()=>{
    if (!confirm('¿Eliminar '+item.name+'?')) return;
    await api(type+'/'+item.id,'DELETE');
    if (placeId===item.id) $('place-form').reset();
    if (tripId===item.id) $('trip-form').reset();
    await load(); message('Registro eliminado.');
  };
  function edit(t) {
    tripId=t.id; via=[...t.via]; from.value=t.origin; to.value=t.destination;
    $('trip-name').value=t.name; $('leaves').value=t.departure;
    $('lead').value=t.lead_minutes; $('trip-radius').value=t.radius_m;
    $('min-users').value=t.minimum_users; $('trip-active').checked=t.active; $('trip-push').checked=t.push;
    $('week').querySelectorAll('input').forEach(x=>x.checked=t.weekdays.includes(+x.value));
    $('trip-types').querySelectorAll('input').forEach(x=>x.checked=t.categories.includes(x.value));
    $('trip-heading').textContent='Editar viaje'; mode.value='via'; draw(true);
  }
  async function preview(t) {
    edit(t);
    $('route-map').scrollIntoView({block:'center'});
    const hits=await api('trips/'+t.id+'/incidents');
    if (tripId!==t.id) return;
    $('trip-hits').textContent=hits.length+' incidentes cercanos ahora · '+t.name;
    for (const hit of hits) {
      const text=labels[hit.category]+' · '+hit.users+' usuario(s)';
      row('trip-hits',text);
      if (layer) L.circleMarker(point(hit),{color:'#bd4126',radius:9}).bindTooltip(text).addTo(layer);
    }
  }
  async function load() {
    [places,trips]=await Promise.all([api('places'),api('trips')]);
    for (const menu of [from,to]) {
      const old=menu.value;
      menu.replaceChildren(new Option('Elige un lugar',''),...places.map(p=>new Option(p.name,p.id)));
      menu.value=place(old)?old:'';
    }
    $('places-list').replaceChildren(); $('trip-list').replaceChildren();
    places.forEach(p=>row('places-list',p.name,{
      Editar:()=>{placeId=p.id; mode.value='place'; $('place-name').value=p.name;
        $('place-lat').value=p.lat; $('place-lon').value=p.lon; map?.setView(point(p),15); draw(); $('place-name').focus();},
      Eliminar:remove('places',p)
    }));
    if (!trips.length) $('trip-list').textContent='Guarda un origen y un destino para comenzar.';
    trips.forEach(t=>row('trip-list',t.name+' · '+t.departure+' · '+t.weekdays.map(i=>days[i-1]).join(' ')+
      ' · '+(t.active?t.lead_minutes+' min antes':'Pausado'),{
      'Ver ruta e incidentes':()=>preview(t),
      Editar:()=>{edit(t);$('trip-name').focus();},
      [t.active?'Pausar':'Activar']:async()=>{
        const {id,...data}=t;
        await api('trips/'+id,'PUT',{...data,active:!t.active});
        if (tripId===id) $('trip-active').checked=!t.active;
        await load();
      },Eliminar:remove('trips',t)
    }));
    draw();
  }
  $('place-form').onreset=()=>{placeId=null;queueMicrotask(()=>draw());};
  $('trip-form').onreset=()=>{
    tripId=null; via=[]; mode.value='place'; $('trip-heading').textContent='2. Programa tu viaje';
    queueMicrotask(()=>draw());
  };
  $('place-form').onsubmit=safe(async()=>{
    await api(placeId?'places/'+placeId:'places',placeId?'PUT':'POST',{
      name:$('place-name').value.trim(),lat:+$('place-lat').value,lon:+$('place-lon').value});
    $('place-form').reset(); await load(); message('Lugar guardado.');
  });
  $('trip-form').onsubmit=safe(async()=>{
    const weekdays=selected('week').map(Number);
    if (!weekdays.length) throw Error('Selecciona al menos un día.');
    if (from.value===to.value && !via.length) throw Error('Elige otro destino o añade puntos intermedios.');
    await api(tripId?'trips/'+tripId:'trips',tripId?'PUT':'POST',{
      name:$('trip-name').value.trim(),origin:from.value,destination:to.value,via,weekdays,
      departure:$('leaves').value,lead_minutes:+$('lead').value,radius_m:+$('trip-radius').value,
      minimum_users:+$('min-users').value,categories:selected('trip-types'),
      active:$('trip-active').checked,push:$('trip-push').checked});
    $('trip-form').reset(); await load(); message('Viaje guardado.');
  });
  async function alerts() {
    const items=(await api('alerts')).filter(a=>a.payload.trip);
    $('trip-alerts').replaceChildren();
    for (const {payload:p,received_at:date} of items.slice(0,8))
      row('trip-alerts',p.trip_name+' · '+labels[p.category]+' · Salida '+p.departure.slice(0,5)+' · '+new Date(date).toLocaleString());
  }
  const storage='qc-device-id';
  $('enable-push').onclick=safe(async()=>{
    if (!('PushManager' in window) || !navigator.serviceWorker) throw Error('Usa HTTPS o localhost en un navegador compatible.');
    if (await Notification.requestPermission()!=='granted') throw Error('Permiso de notificaciones denegado.');
    await navigator.serviceWorker.register('/sw.js');
    const reg=await navigator.serviceWorker.ready;
    const {key}=await api('push/key');
    const sub=await reg.pushManager.getSubscription() || await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
    const result=await api('push/subscriptions','POST',sub.toJSON());
    localStorage.setItem(storage,result.id); message('Navegador vinculado. Activa el envío en tus viajes.');
  });
  $('disable-push').onclick=safe(async()=>{
    const id=localStorage.getItem(storage);
    if (id) await api('push/subscriptions/'+id,'DELETE');
    const reg=await navigator.serviceWorker?.getRegistration();
    const sub=await reg?.pushManager.getSubscription();
    await sub?.unsubscribe(); localStorage.removeItem(storage); message('Navegador desvinculado.');
  });
  navigator.serviceWorker?.addEventListener('message',e=>{
    if (e.data==='viajes') {location.hash='viajes'; if(timer) safe(alerts)();}
  });
  return {
    start(){
      epoch++; $('planner').hidden=false; initMap(); message('Elige tus lugares y configura la salida en hora de Quito.');
      safe(load)(); safe(alerts)(); clearInterval(timer); timer=setInterval(safe(alerts),30000);
    },
    stop(){
      epoch++; clearInterval(timer); timer=null; places=[]; trips=[]; via=[];
      $('planner').hidden=true; $('place-form').reset(); $('trip-form').reset();
      for (const id of ['places-list','trip-list','trip-alerts','trip-hits','trip-from','trip-to']) $(id).replaceChildren();
      layer?.clearLayers(); map?.setView([-.1873,-78.4872],13);
      message('Inicia sesión para guardar lugares y recorridos.');
    }
  };
}
