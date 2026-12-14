"""Spatial interpolation and forecast-window integration shared by the pilot and standalone runner."""
import numpy as np

POINTS={'Delhi':(28.65,77.30),'Shadipur':(28.6515,77.1473)}

def interp(grid,lat,lon,y,x):
 ys=np.argsort(lat);xs=np.argsort(lon);la=lat[ys];lo=lon[xs]
 if not la[0]<=y<la[-1] or not lo[0]<=x<lo[-1]:raise ValueError('outside box')
 j=np.searchsorted(la,y,side='right')-1;i=np.searchsorted(lo,x,side='right')-1
 fy=(y-la[j])/(la[j+1]-la[j]);fx=(x-lo[i])/(lo[i+1]-lo[i])
 w=np.outer([1-fy,fy],[1-fx,fx])
 if abs(w.sum()-1)>1e-9:raise ValueError('weights')
 corners=grid[np.ix_(ys[j:j+2],xs[i:i+2])]
 if not np.isfinite(corners).all():raise ValueError('invalid corner')
 return float((w*corners).sum())

def integrate(start, stop, knots, temp, rain):
    edges = sorted({start,stop,*[i for i in knots if start<i<stop]})
    duration = stop-start
    mean = np.trapezoid(np.interp(edges,knots,temp),edges)/duration
    total = sum(v*max(0,min(stop,b)-max(start,b-3))/3 for b,v in zip(knots[1:],rain))
    return float(mean), float(total)
