"""Render a reproducible overview of the actual full-basin raster products."""
from pathlib import Path
import json
import os
ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault('MPLCONFIGDIR', str(ROOT / '.runtime/matplotlib-geoai'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap, BoundaryNorm
from matplotlib.patches import Patch
import numpy as np
import rasterio
import geopandas as gpd

PACKAGE = ROOT / 'output/basin-coverage/geoai-20261117/package'


def main():
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10})
    zones = gpd.read_file(PACKAGE/'ili-balkhash-full-basin.gpkg',layer='subbasins_l7').to_crs(6933)
    boundary = gpd.read_file(PACKAGE/'ili-balkhash-full-basin.gpkg',layer='basin_boundary').to_crs(6933)
    manifests = {kind:json.loads((PACKAGE/f'{kind}-manifest.json').read_text(encoding='utf-8')) for kind in ('dem','landcover')}
    coverage = {kind:next(r['valid_fraction'] for r in meta['records'] if r['zone_id']=='ili-balkhash-full-basin') for kind,meta in manifests.items()}
    fig = plt.figure(figsize=(17,8.5))
    axes = [fig.add_axes([.03,.25,.45,.6]),fig.add_axes([.52,.25,.45,.6])]
    fig.suptitle('Или–Балхаш · весь связанный водосбор',fontsize=23,fontweight='bold',y=.95)
    colors = ['#166534','#c2a142','#b8cf66','#e5b55a','#c84343','#d0c3a5','#eef7ff','#2986c0','#429c86','#168778','#c6c747']
    codes = [10,20,30,40,50,60,70,80,90,95,100]
    names = ['Деревья','Кустарники','Травянистый покров','Пашня','Застройка','Редкая растительность / грунт','Снег и лёд','Вода','Водно-болотные угодья','Мангры','Мхи и лишайники']
    for ax,kind in zip(axes,['dem','landcover']):
        with rasterio.open(PACKAGE/f'{kind}-basin-300m.tif') as src:
            data = src.read(1,masked=True)
            extent = [src.bounds.left,src.bounds.right,src.bounds.bottom,src.bounds.top]
        if kind=='dem':
            artist=ax.imshow(data,extent=extent,cmap='terrain',vmin=300,vmax=5000,interpolation='nearest')
            fig.colorbar(artist,cax=fig.add_axes([.09,.20,.33,.022]),orientation='horizontal',label='Высота поверхности, м · Copernicus DEM GLO-90')
            ax.set_title(f"Рельеф · {len(manifests['dem']['sources'])} исходный тайл",fontsize=15,pad=14)
        else:
            indexed=np.full(data.shape,-1,dtype='int16')
            for index,code in enumerate(codes):
                indexed[(data.data==code) & ~np.ma.getmaskarray(data)]=index
            indexed=np.ma.masked_where(indexed<0,indexed)
            ax.imshow(indexed,extent=extent,cmap=ListedColormap(colors),norm=BoundaryNorm(np.arange(-.5,11,1),11),interpolation='nearest')
            ax.legend(handles=[Patch(facecolor=color,label=name) for color,name,code in zip(colors,names,codes) if np.any(data==code)],loc='upper center',bbox_to_anchor=(.5,-.01),ncol=2,fontsize=8,frameon=False)
            ax.set_title('Земной покров · WorldCover 2021',fontsize=15,pad=14)
        zones.boundary.plot(ax=ax,color='#ffffff',linewidth=.28,alpha=.6)
        boundary.boundary.plot(ax=ax,color='#172b3a',linewidth=.8)
        ax.set_axis_off()
        ax.set_aspect('equal')
    fig.text(.5,.04,'193 подбассейна • обзорная сетка 300 м • EPSG:6933 • Алаколь исключён как отдельный водосбор\n'
             f"Валидные ячейки: рельеф {coverage['dem']:.2%}, земной покров {coverage['landcover']:.2%}. Это не оценка точности или полноты наземных измерений.",
             ha='center',fontsize=9,color='#344454')
    fig.savefig(PACKAGE/'basin-overview.png',dpi=150,facecolor='white',bbox_inches='tight')
    plt.close(fig)


if __name__=='__main__':
    main()
