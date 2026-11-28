"""
Show which LINBO Windows driver profile matches which client model.

This only mirrors, for display, the rule linbo_driverpostsync applies on the
client (linuxmuster-linbo7): the vendor must be equal, the product must
contain the configured value, both case-sensitive, and `*` matches anything.
Validating profiles and publishing the driverpostsync hooks stays in
linuxmuster-tools.
"""


def profile_matches(match, dmi):
    """
    Test if a profile's match.conf applies to a client's DMI values.

    :param match: matchConf of a profile, {'vendor': ..., 'product': ...}
    :type match: dict
    :param dmi: DMI values of a client, {'vendor': ..., 'product': ...}, or None
    :type dmi: dict
    :return: True if LINBO would deploy this profile on this client
    :rtype: bool
    """

    if not match or not dmi:
        return False

    vendor = (match.get('vendor') or '').strip()
    product = (match.get('product') or '').strip()
    client_vendor = (dmi.get('vendor') or '').strip()
    client_product = (dmi.get('product') or '').strip()

    if not vendor or not product:
        return False

    if vendor != '*' and vendor != client_vendor:
        return False

    return product == '*' or product in client_product


def match_inventory(inventory, profiles):
    """
    Add to each inventory entry the names of the driver profiles matching it.

    :param inventory: Entries of GET /v1/linbo/drivers/inventory
    :type inventory: list
    :param profiles: Entries of GET /v1/linbo/drivers/profiles
    :type profiles: list
    :return: The inventory entries, each with a sorted 'profiles' list
    :rtype: list
    """

    for client in inventory:
        client['profiles'] = sorted(
            profile['name']
            for profile in profiles
            if profile_matches(profile.get('matchConf'), client.get('dmi'))
        )
    return inventory
