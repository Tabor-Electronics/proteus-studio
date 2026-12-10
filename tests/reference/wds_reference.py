"""Simple per-sample reference implementations of the WDS waveforms - test oracle only."""
import math


def r(x): return max(0, min(65535, round(x)))  # python round = half-to-even like WDS
def sine(n,cyc,ph,amp,mid):
    ph=ph*2*math.pi/360; return [r(math.sin(i*cyc*2*math.pi/n+ph)*amp+mid) for i in range(n)]
def tri(n,cyc,ph,amp,mid):
    st=360.0/(n/cyc); out=[]; p=ph
    for i in range(n):
        q=p%360.0; k=0.01111111
        u=q*k if q<=90 else (-q*k+2 if q<=270 else q*k-4)
        out.append(r(u*amp+mid)); p+=st
    return out
def ramp(n,cyc,d,ri,f,amp,mid):
    n4=n/cyc;n5=n4*ri/100;n6=n4*d/100;n7=n6+n5;n8=2/n5 if n5>=1e-4 else 0
    n10=n4*(d+ri)/100;n11=n10;n12=n4*f/100;n13=n10;n14=n13+n12;n15=-2/n12 if n12>=1e-4 else 0
    out=[]
    for i in range(n):
        t=i%n4
        u=(n8*(t-n6)-1) if (n6<=t<=n7) else ((n15*(t-n13)+1) if (n13<=t<=n14) else (1 if (n10<=t<=n11) else -1))
        out.append(r(u*amp+mid))
    return out
def sinc(n,cyc,zc,amp,mid):
    n5=n/cyc;n6=zc//2;n7=2*math.pi/n5;x=math.pi;out=[];c=0
    while c<n:
        while x>1e-12:
            out.append(r(math.sin(n6*x)/(x*n6)*amp+mid)); x-=n7; c+=1
            if c>=n: return out
        out.append(r(amp+mid)); c+=1
        if c>=n: return out
        x+=n7
        while x<math.pi:
            out.append(r(math.sin(n6*x)/(x*n6)*amp+mid)); x+=n7; c+=1
            if c>=n: return out
        x%=math.pi; x=math.pi-x
    return out
