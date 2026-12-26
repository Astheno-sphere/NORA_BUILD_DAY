// Host-injected libraries only. No CDN or map tile requests.
function network(node,r){
  const lib=globalThis.maplibregl
  if(!lib?.Map || !lib.supported?.())return
  const {nodes,edges,shapes}=r.network
  const features=edges.map(([u,v],i)=>({
    type:'Feature',properties:{edge:i},geometry:{type:'LineString',coordinates:shapes?.[i]||[nodes[u],nodes[v]]}
  }))
  const map=new lib.Map({container:node,style:{version:8,sources:{},layers:[]},center:nodes[0],zoom:12})
  map.on('load',()=>{
    map.addSource('service',{type:'geojson',data:{type:'FeatureCollection',features}})
    map.addLayer({id:'edges',source:'service',type:'line',paint:{'line-width':4,'line-color':'#148173'}})
    const bounds=new lib.LngLatBounds()
    nodes.forEach(n=>bounds.extend(n))
    map.fitBounds(bounds,{padding:30})
    if(globalThis.deck?.MapboxOverlay && globalThis.deck?.ScatterplotLayer){
      const layer=new globalThis.deck.ScatterplotLayer({id:'depots',data:[nodes[0]],
        getPosition:d=>d,getRadius:8,radiusUnits:'pixels',getFillColor:[222,128,38]})
      map.addControl(new globalThis.deck.MapboxOverlay({layers:[layer]}))
    }
  })
  return ()=>map.remove()
}
function economics(node,r){
  if(!globalThis.echarts?.init)return
  const plot=globalThis.echarts.init(node)
  plot.setOption({tooltip:{trigger:'axis'},xAxis:{type:'category',data:r.cash.map((_,i)=>i)},
    yAxis:{type:'value',name:'NOK'},series:[{type:'bar',name:'Cash flow',data:r.cash}]})
  return ()=>plot.dispose()
}
function arrayScene(node,r){
  const T=globalThis.THREE
  if(!T?.WebGLRenderer)return
  const renderer=new T.WebGLRenderer({antialias:true})
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(42,node.clientWidth/360,.1,500)
  renderer.setSize(node.clientWidth,360)
  node.append(renderer.domElement)
  const group=new T.Group()
  const panel=new T.BoxGeometry(.95,.08,1.93),material=new T.MeshNormalMaterial()
  for(const j of r.after.jobs){
    const mesh=new T.Mesh(panel,material)
    mesh.position.set(j.x-r.params.columns/2,0,j.y-r.params.rows)
    group.add(mesh)
  }
  scene.add(group)
  camera.position.set(0,36,32)
  camera.lookAt(0,0,0)
  node.onpointermove=e=>{
    group.rotation.y=e.offsetX/node.clientWidth*Math.PI
    renderer.render(scene,camera)
  }
  renderer.render(scene,camera)
  return ()=>{panel.dispose();material.dispose();renderer.dispose()}
}
let dispose
export function optionalViews(root,model,result){
  dispose?.()
  const draw={winter:network,solar:economics,install:arrayScene}[model]
  if(!draw)return
  const node=document.createElement('div')
  node.style.height='360px'
  root.append(node)
  try{dispose=draw(node,result)}catch{dispose=null}
  if(!dispose)node.remove()
}
