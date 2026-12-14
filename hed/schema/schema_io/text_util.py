"""Functions for parsing text from dataframes/text formats"""

import re

# Might need separate version again for wiki
header_attr_expression = '([^ ,]+?)="(.*?)"'
attr_re = re.compile(header_attr_expression)


def _parse_header_attributes_line(version_line):
    matches = {}
    unmatched = []
    last_end = 0

    for match in attr_re.finditer(version_line):
        start, end = match.span()

        # If there's unmatched content between the last match and the current one.
        if start > last_end:
            unmatched.append(version_line[last_end:start])

        matches[match.group(1)] = match.group(2)
        last_end = end

    # If there's unmatched content after the last match
    if last_end < len(version_line):
        unmatched.append(version_line[last_end:])

    unmatched = [m.strip() for m in unmatched if m.strip()]
    return matches, unmatched


def _validate_attribute_string(attribute_string):
    """Raises ValueError on bad input"""
    pattern = r"^[A-Za-z]+(=.+)?$"
    match = re.fullmatch(pattern, attribute_string)
    if match:
        return match.group()
    raise ValueError(f'Malformed attribute {attribute_string}. Valid formatting is: attribute, or attribute="value"')


def add_attribute_value(attributes, name, value):
    """Add one value of a schema attribute to the attributes of an element, combining repeated names.

    An element may list the same attribute more than once, in one case or in several: schema attribute and
    schema property names are case-insensitive (specification 3.1.5). All the values are kept: the values of a
    repeated attribute are joined with commas under the first spelling, so ``relatedTag=Event`` and
    ``RelatedTag=Action`` give ``relatedTag`` the value ``Event,Action``.

    Parameters:
        attributes (dict): The attributes found so far, changed in place.
        name (str): The attribute name as written.
        value (str or bool): The value, or True for an attribute written without one.
    """
    folded = name.casefold()
    stored = next((key for key in attributes if key.casefold() == folded), None)
    if stored is None:
        attributes[name] = value
    elif isinstance(value, str):
        existing = attributes[stored]
        attributes[stored] = f"{existing},{value}" if isinstance(existing, str) else value


def parse_attribute_string(attr_string):
    """Parse attributes for a single element into a dict.

    Parameters:
        attr_string(str): Formatted attributes (a=b, c=d, etc.)

    Returns:
        attributes(dict): The located attributes. Can be empty.

    Raises:
        ValueError: Very malformed input.
    """
    if attr_string:
        attributes_split = [x.strip() for x in attr_string.split(",")]

        final_attributes = {}
        for attribute in attributes_split:
            # Raises error on very invalid
            _validate_attribute_string(attribute)
            split_attribute = attribute.split("=")
            value = True if len(split_attribute) == 1 else split_attribute[1]
            add_attribute_value(final_attributes, split_attribute[0], value)
        return final_attributes
    elif attr_string == "":
        return {}
