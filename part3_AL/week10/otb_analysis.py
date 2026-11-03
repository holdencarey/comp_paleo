# %% [markdown]
# # Part 1 — Positron and Python Basics
#
# ## What is a virtual environment?
# A virtual environment is a self-contained directory that allows you to use Python (among other applications) without directly interfering with outher projects. Its a sandbox. 
# %% Setup — confirm numpy and pandas import
import numpy as np
import pandas as pd
print(np.__version__, pd.__version__)

# %% Part 1 — Python language features

# 1. List comprehension
ages_ma = [3.4, 2.9, 1.8, 1.5]
ages_ka = [age * 1000 for age in ages_ma]
print(ages_ka)

# 2. Dict comprehension
genera = ["Homo", "Paranthropus", "Kenyanthropus"]
name_lengths = {genus: len(genus) for genus in genera}
print(name_lengths)

# 3a. enumerate
elements = ["cranium", "molar", "femur"]
for i, element in enumerate(elements):
    print(i, element)
# 3b. zip
catalog_numbers = ["KNM-ER 1470", "KNM-ER 406", "KNM-WT 15000"]
for cat, element in zip(catalog_numbers, elements):
    print(cat, element)

# 4. *args and **kwargs
def describe_specimen(*elements, **details):
    print("Elements:", elements)
    print("Details:", details)

describe_specimen("mandible", "molar", taxon="Paranthropus boisei", age_ma=2.3)

# 5. lambda
specimens = [("KNM-ER 1470", 1.9), ("KNM-WT 17000", 2.5), ("KNM-ER 406", 1.7)]
by_age = sorted(specimens, key=lambda s: s[1])
print(by_age)

# %% Part 2 — NumPy
#
## 2.1
ages = np.array([4.2, 3.9, 3.4, 2.9, 2.5, 2.3, 1.9, 1.8, 1.6, 1.5])  # Ma
print(ages.dtype)
print(ages.shape)
print(ages.ndim)
ages_ka = ages * 1000
print(ages_ka)

# 2.2
molars = np.array([
    [14.1, 13.2, 2.1],
    [15.8, 14.9, 2.6],
    [12.3, 11.7, 1.8],
    [16.5, 15.2, 2.9],
    [13.0, 12.4, 1.9],
])

print(molars[0, :])
print(molars[:, 1])
print(molars.mean(axis=0))
print(molars.std(axis=1))

# 2.3
window = ages[(ages >= 1.8) & (ages <= 2.5)]
print(window)

picked = ages[[0, 4, 9]]
print(picked)

extremes = ages[(ages > 3.5) | (ages < 1.7)]
print(extremes)

# %% Part — 2.3
# Numpy arrays store numbers of a single type in one continuous block of memory, so an operation like ages * 1000 runs in C code across the whole array at once. A python loop handles one element at a time and checks each value's type on every step. A loop is still need when each step depends on the result of the step before it.

# %% [markdown]
## Part 3 - pandas

# %% 3.1
locality_counts = pd.Series(
    [410, 265, 142, 37, 71, 120],
    index=["Koobi Fora", "Ileret", "Kanapoi", "Lomekwi", "Allia Bay", "Nachukui"],
)
print(locality_counts.loc["Kanapoi"])             # label-based access
print(locality_counts.iloc[0])                    # integer-position access
print(locality_counts[locality_counts > 100])

# %% 3.2
specimens = pd.DataFrame({
    "specimen_id": ["OTB-101", "OTB-102", "OTB-103", "OTB-104", "OTB-105", "OTB-106", "OTB-107", "OTB-108", "OTB-109", "OTB-110"],
    "taxon": ["Australopithecus", "Australopithecus", "Australopithecus", "Paranthropus", "Paranthropus", "Paranthropus", "Homo", "Homo", "Homo", "Paranthropus"],
    "locality": ["Kanapoi", "Allia Bay", "Kanapoi", "Koobi Fora", "Ileret", "Lomekwi", "Koobi Fora", "Ileret", "Koobi Fora", "Koobi Fora"],
    "age_ma": [4.1, 3.9, 4.0, 1.9, 1.6, 2.5, 1.9, 1.5, 1.7, 1.8],
    "element": ["mandible", "tibia", "humerus", "cranium", "molar", "cranium", "cranium", "femur", "molar", "mandible"],
})
specimens.info()
print(specimens.describe())

# %% 3.2
print(specimens.loc[specimens["taxon"] == "Homo", ["specimen_id", "locality", "age_ma"]])

print(specimens.iloc[0:3, 0:3])

# %% 3.3
specimens["age_ka"] = specimens["age_ma"] * 1000
specimens["epoch"] = specimens["age_ma"].apply(
    lambda x: "Pliocene" if x >= 2.58 else "Pleistocene"
)
print(specimens.head())

# %% 3.4
print(specimens.sort_values("age_ma", ascending=False))
by_taxon = specimens.groupby("taxon")["age_ma"].agg(["count", "mean", "min", "max"])
print(by_taxon)

# %% [markdown]
# The three Australopith speciments are older than 3.9 Ma, so they fall in the Pliocene. Paranthropus and Homo overlap in time and are found at the same localities. 

# %% Part 4 - OTB Analysis

# 4.1
df = pd.read_csv("otb_fossils.tsv", sep="\t")

print(df.shape)
print(df.dtypes)
print(df.isnull().sum())
print(df.describe())
print(df.head())

# %% [markdown]
# 28 specimens have no numeric chronometric age
# Discovered by is missing for 447 specimens
# 335 specimens are identified only as "Hominini" with no genus

# %% 4.2
# %% 4.2.1
print(df["scientific_name"].value_counts())
# %% [markdown]
# Hominini 335, Australopithecus anamensis 242, Paranthropus boisei 205, Homo erectus 154, Homo habilis 100, Homo 91, Paranthropus aethiopicus 66, Australopithecus 28, Paranthropus 20, Kenyanthropus platyops 2

# %% 4.2.2 
age_by_locality = df.groupby("locality")["earliest_chronometric_age"].agg(["count", "mean", "min", "max"])
print(len(age_by_locality), "localities in total")
print(age_by_locality.sort_values("count", ascending=False).head(15))
# %% [markdown]
# Kanapoi had the most specimens and the oldest mean. Most others cluster in the range of 1.5-2 Ma

# %% 4.2.3
print(df["preparations"].value_counts())
# %% [markdown]
# There are 688, which is a majority of the skeletal elements (55%)

# %% 4.3.4
taxa_per_locality = df.groupby("locality")["scientific_name"].nunique()
specimens_per_locality = df.groupby("locality").size()

single_taxon = taxa_per_locality[taxa_per_locality == 1]
print(len(single_taxon), "of", len(taxa_per_locality), "localities have only one taxon")
# %% [markdown]
# 111 of 166 localities have only one taxon

# %% 4.3
ages = df["earliest_chronometric_age"].dropna().to_numpy()
mean_age = ages.mean()
std_age = ages.std()
within_1sd = np.abs(ages - mean_age) <= std_age
proportion = within_1sd.mean()
 
print(f"mean = {mean_age:.2f} Ma, std = {std_age:.2f} Ma")
print(f"proportion within 1 SD = {proportion:.2%}")

# %% 4.4
df.loc[df["earliest_chronometric_age"] < 2.58, "epoch"] = "Pleistocene"
df.loc[df["earliest_chronometric_age"] >= 2.58, "epoch"] = "Pliocene"
print(df["epoch"].value_counts(dropna=False))
print(df.groupby("epoch")["scientific_name"].value_counts())
# %% [markdown]
# The Pliocene sample is dominated by Australipiceus anamensis with some P. aethipicus and Kenyanthropus platyops. Homo and P. boisei appear in the Pleistocene with many other genera. There is a lot of unidentified Hominini.