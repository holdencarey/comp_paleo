# %% [markdown]
# # analysis.py — Tiputini camera-trap mammals
#
# Section 4 (Importing data into Python) and Section 5 (Analysis) of the
# final project. The same code goes into final_report.qmd; this script lets
# you make the slide figures now, without Quarto.
#
# Run from the part4_finalproject folder, with the venv active:
#     python analysis.py
#
# Makes:
#     figures/fig_stations.png       study design map (overview slide)
#     figures/fig_detection_rate.png most-detected mammals (analysis slide)
#     figures/fig_accumulation.png   species accumulation + Chao2 (analysis slide)
#     tables/species_table.csv       one row per taxon (report table)
#
# Question: What terrestrial mammals use the TBS camera grid, and did six
# weeks of sampling capture the community?

# %% Imports
import textwrap
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sqlalchemy import create_engine

from config import DSN   # credentials stay in config.py (never committed)

# %% Settings — every analysis choice in one place
INDEPENDENCE_MINUTES = 30   # same species, same station, < 30 min apart = same visit
N_RANDOMIZATIONS = 500      # random orderings of camera-days for the accumulation curve
SEED = 2026                 # fixed seed so the figures are identical on every run

FIG_DIR = Path("figures")
TABLE_DIR = Path("tables")
FIG_DIR.mkdir(exist_ok=True)
TABLE_DIR.mkdir(exist_ok=True)

# Figure style: large text so slides read from the back of the room
BLUE, ORANGE, INK, MUTED = "#257de0", "#f47230", "#191919", "#666666"
plt.rcParams.update({
    "font.size": 13, "axes.titlesize": 15, "axes.titleweight": "bold",
    "axes.titlelocation": "left", "axes.labelcolor": INK, "text.color": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": MUTED,
    "axes.spines.top": False, "axes.spines.right": False,
    "figure.dpi": 100, "savefig.dpi": 300, "savefig.bbox": "tight",
})


def add_caption(ax, text, width=105):
    """Small grey source/method note below the x-axis label."""
    ax.text(0, -0.17, textwrap.fill(text, width), transform=ax.transAxes,
            ha="left", va="top", color=MUTED, fontsize=10)


# %% [markdown]
# ## Section 4 — Importing data into Python
#
# One query joins four tables: each detection gets its station (through its
# deployment) and its taxon. A second query gets the sampling effort.

# %% Connect and load the detections
engine = create_engine(DSN)

detections_query = """
    SELECT cd.detection_id,
           s.monitor_id,
           d.camera_id,
           cd.detected_at,
           t.scientific_name,
           t.common_name,
           t.taxonomic_rank,
           cd.number_of_individuals,
           cd.needs_review
    FROM camera_detections cd
    JOIN deployments d ON d.deployment_id = cd.deployment_id
    JOIN stations    s ON s.monitor_id    = d.monitor_id
    JOIN taxa        t ON t.taxon_id      = cd.taxon_id
    ORDER BY s.monitor_id, cd.detected_at
"""
detections = pd.read_sql(detections_query, engine)
detections["detected_at"] = pd.to_datetime(detections["detected_at"])

print(f"{len(detections)} detection rows, {detections.shape[1]} columns")
print(detections.head())

# %% Load the sampling effort (one row per deployment)
effort_query = """
    SELECT s.monitor_id, s.lat, s.long, s.utm_x, s.utm_y,
           d.deployment_id, d.camera_id, d.start_date, d.end_date, d.trap_nights
    FROM deployments d
    JOIN stations s ON s.monitor_id = d.monitor_id
    ORDER BY s.monitor_id, d.start_date
"""
effort = pd.read_sql(effort_query, engine)
effort["start_date"] = pd.to_datetime(effort["start_date"])
effort["end_date"] = pd.to_datetime(effort["end_date"])

n_stations = effort["monitor_id"].nunique()
total_trap_nights = int(effort["trap_nights"].sum())
survey_start = effort["start_date"].min().date()
survey_end = effort["end_date"].max().date()
print(f"{n_stations} stations, {len(effort)} deployments, {total_trap_nights} trap-nights, "
      f"{survey_start} to {survey_end}")


# %% [markdown]
# ## Section 5 — Analysis
#
# ### 5.1 Independent detections
#
# One animal lingering in front of a camera makes several videos. Counting
# videos would inflate common, slow-moving species, so consecutive videos of the
# same taxon at the same station less than 30 minutes apart are merged into one
# independent detection (a widely used camera-trap convention).

# %% Apply the 30-minute independence rule
det = detections.sort_values(["monitor_id", "scientific_name", "detected_at"]).copy()
gap = det.groupby(["monitor_id", "scientific_name"])["detected_at"].diff()
det["independent"] = gap.isna() | (gap > pd.Timedelta(minutes=INDEPENDENCE_MINUTES))
events = det[det["independent"]].copy()

n_videos = len(det)
n_events = len(events)
n_events_review = int(events["needs_review"].sum())
print(f"{n_videos} mammal video records -> {n_events} independent detections "
      f"({n_events_review} flagged needs_review)")


# %% [markdown]
# ### 5.2 Species table: detection rate and number of stations
#
# Detection rate (relative abundance index, RAI) = independent detections per
# 100 trap-nights. It corrects for effort, but it is an index of how often a
# species walks past a camera, not a count of animals.

# %% Build the species table
species_table = (
    events.groupby(["scientific_name", "common_name", "taxonomic_rank"])
    .agg(detections=("detection_id", "size"),
         stations=("monitor_id", "nunique"))
    .reset_index()
)
species_table["rai"] = 100 * species_table["detections"] / total_trap_nights
species_table["pct_stations"] = 100 * species_table["stations"] / n_stations
species_table = species_table.sort_values(
    ["detections", "scientific_name"], ascending=[False, True]).reset_index(drop=True)

species_table.to_csv(TABLE_DIR / "species_table.csv", index=False)

species_level = species_table[species_table["taxonomic_rank"] == "species"]
n_species = len(species_level)
n_singletons = int((species_level["detections"] == 1).sum())
top = species_level.iloc[0]
print(species_table.round(2).to_string())


# %% Figure: most-detected mammals
fig_rate = species_table.head(12).iloc[::-1]          # top 12, largest at the top
labels = [f"{c} ({s})" if r != "species" else c
          for c, s, r in zip(fig_rate["common_name"], fig_rate["scientific_name"],
                              fig_rate["taxonomic_rank"])]

fig, ax = plt.subplots(figsize=(9, 6))
ax.barh(labels, fig_rate["rai"], color=BLUE, height=0.7)
for y, value in enumerate(fig_rate["rai"]):
    ax.text(value + 0.3, y, f"{value:.1f}", va="center", color=MUTED, fontsize=11)
ax.set_xlabel("Independent detections per 100 trap-nights")
ax.set_title(f"The {top['common_name'].lower()} is detected most often: "
             f"{top['rai']:.0f} per 100 trap-nights")
ax.tick_params(axis="y", length=0, labelcolor=INK)
ax.spines["left"].set_visible(False)
add_caption(ax, f"Top 12 of {len(species_table)} taxa. {total_trap_nights} trap-nights at "
         f"{n_stations} stations, {survey_start} to {survey_end}. "
         "Records not identified to species are shown with their scientific group.")
fig.savefig(FIG_DIR / "fig_detection_rate.png")
plt.close(fig)


# %% [markdown]
# ### 5.3 Did six weeks capture the community?
#
# Sampling unit: one camera-day (one station on one calendar date it was
# deployed). Only records identified to species are used, because "Rodentia"
# or "Mazama" could be species already on the list.
#
# * Species accumulation curve: put the camera-days in a random order, count
#   how many species have been seen after each one, repeat 500 times, and
#   average. A curve that levels off means more effort would find few new species.
# * Chao2 (bias-corrected; Chao 1987): estimates how many species are present,
#   including ones never detected, from the number of species seen on exactly
#   one camera-day (Q1, "uniques") and exactly two (Q2, "duplicates").

# %% Build the camera-day x species incidence matrix
# Every calendar date each station had a camera out (union over its deployments)
camera_days = (
    effort.assign(date=[pd.date_range(s, e, freq="D")
                        for s, e in zip(effort["start_date"], effort["end_date"])])
    .explode("date")[["monitor_id", "date"]]
    .drop_duplicates()
    .reset_index(drop=True)
)
camera_days["unit"] = np.arange(len(camera_days))

species_events = events[events["taxonomic_rank"] == "species"].copy()
species_events["date"] = species_events["detected_at"].dt.normalize()
species_events = species_events.merge(camera_days, on=["monitor_id", "date"], how="left")
assert species_events["unit"].notna().all(), "a detection falls outside its deployment dates"

species_list = sorted(species_events["scientific_name"].unique())
incidence = np.zeros((len(camera_days), len(species_list)), dtype=bool)
incidence[species_events["unit"].astype(int),
          species_events["scientific_name"].map({s: i for i, s in enumerate(species_list)})] = True
n_camera_days = incidence.shape[0]

# %% Species accumulation curve (random orderings of camera-days)
rng = np.random.default_rng(SEED)
curves = np.empty((N_RANDOMIZATIONS, n_camera_days))
for r in range(N_RANDOMIZATIONS):
    order = rng.permutation(n_camera_days)
    seen = np.logical_or.accumulate(incidence[order], axis=0)  # species seen so far
    curves[r] = seen.sum(axis=1)

effort_axis = np.arange(1, n_camera_days + 1)
curve_mean = curves.mean(axis=0)
curve_lo, curve_hi = np.percentile(curves, [2.5, 97.5], axis=0)

# New species expected per additional 100 camera-days at the end of the survey
slope_last100 = curve_mean[-1] - curve_mean[-101]

# %% Chao2 estimate of total species richness, with 95% CI
def chao2(incidence_matrix, z=1.96):
    """Bias-corrected Chao2 (Chao 1987) with the log-normal 95% CI used by EstimateS.

    incidence_matrix: sampling units (rows) x species (columns), True = detected.
    """
    m = incidence_matrix.shape[0]                    # number of sampling units
    freq = incidence_matrix.sum(axis=0)              # units each species was found in
    s_obs = int((freq > 0).sum())
    q1 = int((freq == 1).sum())                      # uniques
    q2 = int((freq == 2).sum())                      # duplicates
    k = (m - 1) / m

    estimate = s_obs + k * q1 * (q1 - 1) / (2 * (q2 + 1))
    variance = (k * q1 * (q1 - 1) / (2 * (q2 + 1))
                + k**2 * q1 * (2 * q1 - 1) ** 2 / (4 * (q2 + 1) ** 2)
                + k**2 * q1**2 * q2 * (q1 - 1) ** 2 / (4 * (q2 + 1) ** 4))

    unseen = estimate - s_obs
    if unseen <= 0:                                  # nothing left undetected
        return dict(s_obs=s_obs, q1=q1, q2=q2, estimate=estimate, lower=s_obs, upper=s_obs)
    c = np.exp(z * np.sqrt(np.log(1 + variance / unseen**2)))
    return dict(s_obs=s_obs, q1=q1, q2=q2, estimate=estimate,
                lower=s_obs + unseen / c, upper=s_obs + unseen * c)

richness = chao2(incidence)
pct_detected = 100 * richness["s_obs"] / richness["estimate"]
print(f"Observed {richness['s_obs']} species on {n_camera_days} camera-days "
      f"(Q1 = {richness['q1']}, Q2 = {richness['q2']}); "
      f"Chao2 = {richness['estimate']:.1f} "
      f"(95% CI {richness['lower']:.1f}-{richness['upper']:.1f}); "
      f"{pct_detected:.0f}% of estimated richness detected; "
      f"{slope_last100:.2f} new species per 100 camera-days at the end")


# %% Figure: species accumulation curve with the Chao2 estimate
fig, ax = plt.subplots(figsize=(9, 5.5))
ax.axhspan(richness["lower"], richness["upper"], color=ORANGE, alpha=0.12, lw=0)
ax.axhline(richness["estimate"], color=ORANGE, lw=2, ls="--")
ax.fill_between(effort_axis, curve_lo, curve_hi, color=BLUE, alpha=0.18, lw=0)
ax.plot(effort_axis, curve_mean, color=BLUE, lw=2)

# Direct labels instead of a legend box
ax.text(n_camera_days * 0.02, richness["estimate"] + 1.5,
        f"Chao2 estimate: {richness['estimate']:.0f} species "
        f"(95% CI {richness['lower']:.0f}–{richness['upper']:.0f})",
        color=ORANGE, fontsize=12, fontweight="bold")
ax.text(n_camera_days * 0.98, curve_mean[-1] - 5,
        f"Observed: {richness['s_obs']} species", color=BLUE, fontsize=12,
        fontweight="bold", ha="right")

ax.set_xlim(0, n_camera_days * 1.01)
ax.set_ylim(0, max(richness["upper"], curve_hi.max()) * 1.08)
ax.set_xlabel("Sampling effort (camera-days)")
ax.set_ylabel("Mammal species detected")
curve_trend = "the curve is still rising" if slope_last100 >= 0.5 else "the curve is levelling off"
ax.set_title(f"Six weeks found about {pct_detected:.0f}% of the estimated species, "
             f"and {curve_trend}")
add_caption(ax, f"Blue: mean of {N_RANDOMIZATIONS} random orderings of camera-days, "
         "band = 95% of orderings. Orange: bias-corrected Chao2 with 95% CI. "
         "Species-level records only.")
fig.savefig(FIG_DIR / "fig_accumulation.png")
plt.close(fig)


# %% Figure: study design map (overview slide)
station_counts = (events.groupby("monitor_id").size()
                  .rename("detections").reset_index())
stations = (effort.drop_duplicates("monitor_id")
            .merge(station_counts, on="monitor_id", how="left")
            .fillna({"detections": 0}))
# Metres east/north of the south-west corner of the grid
stations["east_m"] = stations["utm_x"] - stations["utm_x"].min()
stations["north_m"] = stations["utm_y"] - stations["utm_y"].min()

# Typical spacing: distance from each station to its nearest neighbour
xy = stations[["east_m", "north_m"]].to_numpy()
dist = np.sqrt(((xy[:, None, :] - xy[None, :, :]) ** 2).sum(axis=2))
np.fill_diagonal(dist, np.inf)
spacing_m = float(np.median(dist.min(axis=1)))

size_scale = 6
fig, ax = plt.subplots(figsize=(8, 6.5))
ax.scatter(stations["east_m"], stations["north_m"], s=stations["detections"] * size_scale,
           color=BLUE, alpha=0.75, edgecolor="white", linewidth=2)
for _, row in stations.iterrows():
    ax.annotate(row["monitor_id"], (row["east_m"], row["north_m"]),
                xytext=(0, -16), textcoords="offset points", ha="center",
                va="top", fontsize=9, color=MUTED)
for n in (10, 30, 60):                                 # size legend
    ax.scatter([], [], s=n * size_scale, color=BLUE, alpha=0.75, label=f"{n}")
ax.legend(title="Independent\ndetections", frameon=False, labelspacing=1.6,
          borderpad=1, loc="center left", bbox_to_anchor=(1.0, 0.5))
ax.set_aspect("equal")
ax.margins(0.12)
ax.set_xlabel("Metres east")
ax.set_ylabel("Metres north")
ax.set_title(f"{n_stations} camera stations about {spacing_m:.0f} m apart, "
             f"{total_trap_nights} trap-nights")
add_caption(ax, f"Tiputini Biodiversity Station, Ecuador, {survey_start} to {survey_end}. "
         "Point size = independent mammal detections at that station.")
fig.savefig(FIG_DIR / "fig_stations.png")
plt.close(fig)

print("\nSaved:", *sorted(str(p) for p in FIG_DIR.glob("*.png")),
      TABLE_DIR / "species_table.csv", sep="\n  ")
