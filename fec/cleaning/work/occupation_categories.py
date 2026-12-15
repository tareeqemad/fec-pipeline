"""The category of an occupation: the reviewed table, else the category of its last listed word."""

import re

import pandas as pd

from fec.common.text import upper_text
from fec.vocabulary.work_words import OCCUPATION_CATEGORIES, OCCUPATION_CATEGORY_WORDS


def category_of(occupation: str) -> str:
    """Return the table's category; an unlisted text takes the one of its last listed word (NURSE), else OTHER.

    An empty occupation is NO OCCUPATION: OTHER says the filing names a job that fits no category.
    """
    if not occupation:
        return "NO OCCUPATION"
    if occupation in OCCUPATION_CATEGORIES:
        return OCCUPATION_CATEGORIES[occupation]
    return category_of_last_word(occupation)


def category_of_last_word(occupation: str) -> str:
    """Return the category of the text's last listed word, else OTHER: what a text not in the table gets."""
    for word in reversed(re.findall(r"[A-Z]+", occupation)):
        if word in OCCUPATION_CATEGORY_WORDS:
            return OCCUPATION_CATEGORY_WORDS[word]
    return "OTHER"


def categorize_occupations(occupation_series: pd.Series) -> pd.Series:
    """Return the category of each cleaned occupation; an empty one is read as the text ''."""
    occupations = upper_text(occupation_series)
    categories = {text: category_of(text) for text in occupations.unique()}
    return occupations.map(categories).astype(object)
