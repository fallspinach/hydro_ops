"""Map audited local-watershed polygons and areas not matched to model reaches."""
import argparse
import json
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
import shapely
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = json.loads(args.report.read_text())
    frame = gpd.read_file(report['source'])
    frame.geometry = frame.geometry.make_valid()
    frame = frame.to_crs(5070)
    names = sorted(report['review_basins'], key=lambda b: frame[frame.Basin == b].to_crs(4326).geometry.iloc[0].centroid.y,
                   reverse=True)
    if len(names) != 6:
        raise ValueError('This overview layout expects six flagged basins')
    plt.rcParams.update({'font.size': 11, 'axes.titlesize': 13})
    fig = plt.figure(figsize=(17, 12))
    grid = fig.add_gridspec(3, 3, width_ratios=[1.15, 1, 1], hspace=.50, wspace=.26)
    overview = fig.add_subplot(grid[:, 0])
    frame.to_crs(4326).plot(ax=overview, facecolor='#e8ecef', edgecolor='#bac3ca', linewidth=.25)
    offsets = {'FTCN2': (20, 14), 'TBDN2': (20, -22), 'WWHN2': (20, -3),
               'PITC1': (18, -18), 'MMCC1': (-65, 22), 'ZNRC1': (-55, -18)}
    output_features = []
    for i, name in enumerate(names):
        geom = frame[frame.Basin == name].geometry.iloc[0]
        catches = gpd.read_file(report['weight_files'][name]).to_crs(5070)
        matched = catches[catches.matched_model_reach == 1]
        covered = geom.intersection(shapely.union_all(matched.geometry.array))
        missing = geom.difference(covered)
        basin_geo = gpd.GeoSeries([geom], crs=5070).to_crs(4326)
        missing_geo = gpd.GeoSeries([missing], crs=5070).to_crs(4326)
        basin_geo.plot(ax=overview, color='#92b8ce', edgecolor='#143d59', linewidth=1)
        point = basin_geo.iloc[0].representative_point()
        overview.annotate(name, (point.x, point.y), xytext=offsets[name], textcoords='offset points',
                          fontsize=10, weight='bold', color='#143d59', zorder=20,
                          arrowprops={'arrowstyle': '-', 'color': '#143d59', 'lw': .7},
                          bbox={'facecolor': 'white', 'edgecolor': 'none', 'alpha': .85, 'pad': 1.5})
        axis = fig.add_subplot(grid[i//2, 1+i%2])
        basin_geo.plot(ax=axis, facecolor='#92b8ce', edgecolor='none')
        missing_geo.plot(ax=axis, facecolor='#d64b37', edgecolor='none')
        basin_geo.boundary.plot(ax=axis, color='#143d59', linewidth=.8)
        stats = report['basins'][name]
        axis.set_title(f"{name}  |  {stats['matched_area_fraction']*100:.2f}% matched\n"
                       f"Unmatched: {stats['uncovered_area_km2']:,.1f} km²", loc='left')
        w, s, e, n = basin_geo.total_bounds
        axis.set_xlim(w-(e-w)*.07, e+(e-w)*.07)
        axis.set_ylim(s-(n-s)*.07, n+(n-s)*.07)
        axis.xaxis.set_major_locator(MaxNLocator(3))
        axis.tick_params(axis='x', labelsize=9)
        axis.yaxis.set_major_locator(MaxNLocator(4))
        axis.grid(alpha=.18)
        axis.set_xlabel('Longitude (°)'); axis.set_ylabel('Latitude (°)')
        for category, polygon in [('basin', geom), ('unmatched_area', missing)]:
            output_features.append({'Basin': name, 'category': category, 'geometry': polygon})
    overview.set_title('Location within the basin collection', loc='left')
    overview.set_xlabel('Longitude (°)'); overview.set_ylabel('Latitude (°)')
    overview.grid(alpha=.18)
    fig.suptitle('CNRFC local-inflow audit: six basins below 99% matched catchment coverage',
                 x=.08, ha='left', y=.98, fontsize=18, weight='bold')
    fig.legend(handles=[Patch(facecolor='#92b8ce', edgecolor='#143d59', label='Matched catchment area'),
                        Patch(facecolor='#d64b37', label='Area without a matching CNRFC model reach')],
               loc='lower center', ncol=2, bbox_to_anchor=(.5, .045), frameon=False, fontsize=12)
    fig.text(.5, .02, 'Red means unmatched routing coverage—not missing forcing data. '
             'No runoff has been extrapolated into these areas. Detail panels use different scales.',
             ha='center', fontsize=10, color='#444444')
    fig.subplots_adjust(top=.90, bottom=.13, left=.06, right=.98)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output, dpi=180, facecolor='white')
    fig.savefig(args.output.with_suffix('.pdf'), facecolor='white')
    gpd.GeoDataFrame(output_features, crs=5070).to_file(args.output.with_suffix('.gpkg'), driver='GPKG')
    plt.close(fig)
    print(args.output)


if __name__ == '__main__':
    main()
