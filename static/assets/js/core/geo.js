export function geoDistanceKm(a,b){
  var rad=Math.PI/180,dLat=(b[0]-a[0])*rad,dLng=(b[1]-a[1])*rad;
  var value=Math.sin(dLat/2)*Math.sin(dLat/2)+Math.cos(a[0]*rad)*Math.cos(b[0]*rad)*Math.sin(dLng/2)*Math.sin(dLng/2);
  return 6371*2*Math.atan2(Math.sqrt(value),Math.sqrt(1-value));
}
export function routeDistanceKm(coords){var total=0;for(var i=1;i<coords.length;i++)total+=geoDistanceKm(coords[i-1],coords[i]);return total;}
export function pointToRouteDistanceKm(coords,point){
  if(!Array.isArray(coords)||coords.length===0||!Array.isArray(point)||point.length<2)return Infinity;
  if(coords.length===1)return geoDistanceKm(coords[0],point);
  var latRad=point[0]*Math.PI/180,kmPerLng=111.32*Math.cos(latRad),kmPerLat=110.574,min=Infinity;
  for(var i=1;i<coords.length;i++){
    var a=coords[i-1],b=coords[i],ax=(a[1]-point[1])*kmPerLng,ay=(a[0]-point[0])*kmPerLat,bx=(b[1]-point[1])*kmPerLng,by=(b[0]-point[0])*kmPerLat,dx=bx-ax,dy=by-ay,lengthSquared=dx*dx+dy*dy;
    var ratio=lengthSquared?Math.max(0,Math.min(1,-(ax*dx+ay*dy)/lengthSquared)):0;
    min=Math.min(min,Math.hypot(ax+ratio*dx,ay+ratio*dy));
  }
  return min;
}
