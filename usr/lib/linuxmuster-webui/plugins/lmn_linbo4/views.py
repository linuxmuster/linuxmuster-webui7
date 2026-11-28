import os
import json

from jadi import component
from aj.auth import authorize
from aj.api.http import get, post, delete, HttpPlugin
from aj.api.endpoint import endpoint, EndpointError, EndpointReturn
from linuxmusterTools.lmnfile import LMNFile
from linuxmusterTools.linbo import LinboImageManager, restart_image_services
from linuxmusterTools.common.checks import NameChecker
from aj.plugins.lmn_common.api import LMNAPI_UNAVAILABLE_MESSAGE
from aj.plugins.lmn_common import lmnapi_client
from aj.plugins.lmn_linbo4.drivers import match_inventory

name_checker = NameChecker()

# Only used to build the linuxmuster-api path: linuxmuster-tools does the
# real validation of profile names.
DRIVER_PROFILE = r'(?P<name>[a-zA-Z0-9][a-zA-Z0-9._\-]*)'

@component(HttpPlugin)
class Handler(HttpPlugin):
    LINBO_PATH = '/srv/linbo'
    GRUB_PATH = f'{LINBO_PATH}/boot/grub'

    def __init__(self, context):
        self.context = context
        self._load_linboImages()

    def _load_linboImages(self):
        self.mgr = None
        if self.context.identity is not None and os.getuid() == 0:
            self.mgr = LinboImageManager()

    @get(r'/api/lmn/linbo4/groups')
    @authorize('lm:linbo:configs')
    @endpoint(api=True)
    def handle_api_list_groups(self, http_context):
        """
        List all start.conf to get linbo groups.

        :param http_context: HttpContext
        :type http_context: HttpContext
        :return: List of linbo4 groups
        :rtype: list
        """

        groups = []
        for file in os.listdir(self.LINBO_PATH):
            path = os.path.join(self.LINBO_PATH, file)
            if (
                file.startswith('start.conf.')
                and name_checker.check_linbo_conf_name(file[len('start.conf.'):])
                and not os.path.islink(path)
                and os.path.isfile(path)
            ):
                groups.append(file[len('start.conf.'):])
        return groups

    @get(r'/api/lmn/linbo4/configs')
    @authorize('lm:linbo:configs')
    @endpoint(api=True)
    def handle_api_configs(self, http_context):
        r = []
        for file in os.listdir(self.LINBO_PATH):
            path = os.path.join(self.LINBO_PATH, file)
            if (
                file.startswith('start.conf.')
                and name_checker.check_linbo_conf_name(file[len('start.conf.'):])
                and not os.path.islink(path)
                and os.path.isfile(path)
            ):
                with LMNFile(path, 'r') as f:
                    data = f.read()
                    os_list = data.get('os', [])
                    linbo_settings = data.get('config', {}).get('LINBO', {})

                images = []
                for OS in os_list:
                    image = OS.get('BaseImage', '')
                    if image.endswith('.qcow2') or image.endswith('.cloop'):
                        images.append(image)

                r.append({
                        'file': file,
                        'images': images,
                        'settings': linbo_settings
                })
        return r

    @get(r'/api/lmn/linbo4/examples/(?P<type>.+)')
    @authorize('lm:linbo:examples')
    @endpoint(api=True)
    def handle_api_examples(self, http_context, type):

        valid_extensions = ['reg', 'postsync', 'prestart']

        r = []
        for file in os.listdir(os.path.join(self.LINBO_PATH, 'examples')):
            if type == "config":
                if file.startswith('start.conf.'):
                    r.append(file)
            elif type in valid_extensions:
                if file.endswith(f'.{type}'):
                    r.append(file)
        return r

    @get(r'/api/lmn/linbo4/icons')
    @authorize('lm:linbo:icons')
    @endpoint(api=True)
    def handle_api_icons(self, http_context):
        icons = []
        available_ext = ['.svg']
        for f in os.listdir(os.path.join(self.LINBO_PATH, 'icons')) :
            if f[-4:] in available_ext:
                icons.append(f)
        return icons

    @get(r'/api/lmn/linbo4/icons/(?P<name>.+)')
    @endpoint(api=False, page=True)
    def handle_api_icons_read(self, http_context, name):
        root = '/srv/linbo/icons/'
        path = os.path.abspath(os.path.join(root, name))

        if not path.startswith(root):
            return http_context.respond_forbidden()
        return http_context.file(path, inline=True, name=name.encode())

    
    @get(r'/api/lmn/linbo4/vdi/(?P<name>.+)')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_get_vdi_image(self, http_context, name=None):
        path = os.path.abspath(os.path.join(self.LINBO_PATH, name))

        if not path.startswith(self.LINBO_PATH + '/'):
            raise EndpointReturn(403)
        if os.path.exists(path):
            with LMNFile(path, 'r') as settings:
                vdiSettings = settings.read()
        else:
            vdiSettings = None
        return vdiSettings

    @post(r'/api/lmn/linbo4/vdi/(?P<name>.+)')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_post_vdi_image(self, http_context, name=None):
        path = os.path.abspath(os.path.join(self.LINBO_PATH, name))

        if not path.startswith(self.LINBO_PATH + '/'):
            raise EndpointReturn(403)
        if os.path.exists(path):
            data = http_context.json_body()
            with open(path, 'w') as settings:
                json.dump(data, settings, indent=4)
            os.chmod(path, 0o755)

    @get(r'/api/lmn/linbo4/config/(?P<name>.+)')
    @authorize('lm:linbo:configs')
    @endpoint(api=True)
    def handle_api_get_config(self, http_context, name=None):
        directory = self.LINBO_PATH
        if name.startswith('examples/'):
            directory = os.path.join(self.LINBO_PATH, 'examples')
            name = name[len('examples/'):]
        if not name.startswith('start.conf.') or not name_checker.check_linbo_conf_name(name[len('start.conf.'):]):
            raise EndpointError(f'{name} is not a valid LINBO config')
        path = os.path.join(directory, name)

        with LMNFile(path, 'r') as f:
            config = f.read()
        return config

    @delete(r'/api/lmn/linbo4/config/(?P<name>.+)')
    @authorize('lm:linbo:configs')
    @endpoint(api=True)
    def handle_api_delete_config(self, http_context, name=None):
        group = name[len('start.conf.'):]
        if not name.startswith('start.conf.') or not name_checker.check_linbo_conf_name(group):
            raise EndpointError(f'{name} is not a valid LINBO config')
        path = os.path.join(self.LINBO_PATH, name)
        grub_cfg_path = os.path.join(self.GRUB_PATH, f'{group}.cfg')
        with LMNFile(path, 'r') as f:
            f.backup()
        os.unlink(path)
        if os.path.isfile(grub_cfg_path):
            os.unlink(grub_cfg_path)

    @post(r'/api/lmn/linbo4/config/(?P<name>.+)')
    @authorize('lm:linbo:configs')
    @endpoint(api=True)
    def handle_api_post_config(self, http_context, name=None):
        if not name.startswith('start.conf.') or not name_checker.check_linbo_conf_name(name[len('start.conf.'):]):
            raise EndpointError(f'{name} is not a valid LINBO config')
        path = os.path.join(self.LINBO_PATH, name)
        data = http_context.json_body()

        with LMNFile(path, 'w') as f:
            f.write(data)

    @get(r'/lmn/download/linbo.iso')
    @endpoint(page=True)
    def handle_linbo_iso(self, http_context):
        return http_context.file('/srv/linbo/linbo.iso', inline=False, name=b'linbo.iso')

    @get(r'/api/lmn/linbo4/images')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_images(self, http_context):
        # Update list of images
        self.mgr.list()
        return [imageGroup.to_dict()
                for name,imageGroup in self.mgr.groups.items()
                ]

    @post(r'/api/lmn/linbo4/images/(?P<image>.+)')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_post_image(self, http_context, image=None):
        data = http_context.json_body()['data']
        diff = http_context.json_body().get('diff', False)
        try:
            self.mgr.save_extras(image, data, diff=diff)
        except (OSError, ValueError, RuntimeError) as e:
            raise EndpointError(e)

    @delete(r'/api/lmn/linbo4/images/(?P<image>.+)')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_delete_image(self, http_context, image=None):
        try:
            self.mgr.delete(image)
        except (OSError, ValueError, RuntimeError) as e:
            raise EndpointError(e)

    @post(r'/api/lmn/linbo4/renameImage/(?P<image>.+)')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_rename_image(self, http_context, image=None):

        new_name = http_context.json_body()['new_name']
        try:
            self.mgr.rename(image, new_name)
        except (OSError, ValueError, RuntimeError) as e:
            raise EndpointError(e)

    @post(r'/api/lmn/linbo4/duplicateImage/(?P<image>.+)')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_duplicate_image(self, http_context, image=None):

        new_name = http_context.json_body()['new_name']
        try:
            self.mgr.duplicate(image, new_name)
        except (OSError, ValueError, RuntimeError) as e:
            raise EndpointError(e)

    @post(r'/api/lmn/linbo4/restoreBackupImage/(?P<image>.+)')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_restore_image(self, http_context, image=None):

        date = http_context.json_body()['date']
        try:
            self.mgr.restore(image, date)
        except (OSError, ValueError, RuntimeError) as e:
            raise EndpointError(e)

    @post(r'/api/lmn/linbo4/deleteBackupImage/(?P<image>.+)')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_delete_backup(self, http_context, image=None):

        date = http_context.json_body()['date']
        try:
            self.mgr.delete(image, date=date)
        except (OSError, ValueError, RuntimeError) as e:
            raise EndpointError(e)

    @post(r'/api/lmn/linbo4/saveBackupImage/(?P<image>.+)')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_save_backup(self, http_context, image=None):

        data = http_context.json_body()['data']
        timestamp = http_context.json_body()['timestamp']
        try:
            self.mgr.save_extras(image, data, timestamp=timestamp)
        except (OSError, ValueError, RuntimeError) as e:
            raise EndpointError(e)

    @delete(r'/api/lmn/linbo4/deleteDiffImage/(?P<image>.+)')
    @authorize('lm:linbo:images')
    @endpoint(api=True)
    def handle_api_delete_diff(self, http_context, image=None):

        try:
            self.mgr.delete(image, diff=True)
        except (OSError, ValueError, RuntimeError) as e:
            raise EndpointError(e)

    @get(r'/api/lmn/linbo4/restart-services')
    @authorize('lm:linbo:configs')
    @endpoint(api=True)
    def handle_api_linbo_restart_services(self, http_context):
        """
        Restart the torrent and multicast services.
        Needed if there was some changes on a image.

        :param http_context: HttpContext
        :type http_context: HttpContext
        """

        try:
            restart_image_services()
            return True
        except Exception as e:
            raise EndpointError(None, message=str(e))

    def _lmnapi(self, method, *args):
        """
        Call a method of the session's linuxmuster-api client and translate
        its errors for the frontend.
        """

        try:
            return getattr(self.context.lmnapi_client, method)(*args)
        except (AttributeError, lmnapi_client.LmnapiUnavailable):
            raise EndpointError(None, message=LMNAPI_UNAVAILABLE_MESSAGE)
        except lmnapi_client.LmnapiError as e:
            raise EndpointError(None, message=str(e))

    @get(r'/api/lmn/linbo4/drivers/profiles')
    @authorize('lm:linbo:drivers')
    @endpoint(api=True)
    def handle_api_list_driver_profiles(self, http_context):
        """
        List the Windows driver profiles of /srv/linbo/drivers with their
        match.conf and the image they are assigned to.

        :param http_context: HttpContext
        :type http_context: HttpContext
        :return: [{'name', 'matchConf': {'vendor', 'product'}, 'image', 'error'}, ...]
        :rtype: list
        """

        profiles = self._lmnapi('list_driver_profiles')
        for profile in profiles:
            profile['image'] = None
            profile['error'] = None
            try:
                profile['image'] = self.context.lmnapi_client.get_driver_profile_image(profile['name'])
            except lmnapi_client.LmnapiError as e:
                # A broken image.conf must not hide the other profiles.
                profile['error'] = str(e)
            except lmnapi_client.LmnapiUnavailable:
                raise EndpointError(None, message=LMNAPI_UNAVAILABLE_MESSAGE)
        return profiles

    @post(r'/api/lmn/linbo4/drivers/profiles')
    @authorize('lm:linbo:drivers')
    @endpoint(api=True)
    def handle_api_create_driver_profile(self, http_context):
        """
        Create a driver profile with one DMI match.

        :param http_context: HttpContext
        :type http_context: HttpContext
        :return: {'name', 'matchConf'}
        :rtype: dict
        """

        data = http_context.json_body()
        return self._lmnapi(
            'create_driver_profile',
            data.get('name', ''),
            data.get('vendor', ''),
            data.get('product', ''),
        )

    @post(r'/api/lmn/linbo4/drivers/profiles/' + DRIVER_PROFILE + r'/match')
    @authorize('lm:linbo:drivers')
    @endpoint(api=True)
    def handle_api_update_driver_profile_match(self, http_context, name=None):
        """
        Replace the match.conf of a driver profile.

        :param http_context: HttpContext
        :type http_context: HttpContext
        :param name: Name of the driver profile
        :type name: string
        :return: {'name', 'matchConf'}
        :rtype: dict
        """

        data = http_context.json_body()
        return self._lmnapi(
            'update_driver_profile_match',
            name,
            data.get('vendor', ''),
            data.get('product', ''),
        )

    @post(r'/api/lmn/linbo4/drivers/profiles/' + DRIVER_PROFILE + r'/image')
    @authorize('lm:linbo:drivers')
    @endpoint(api=True)
    def handle_api_assign_driver_profile_image(self, http_context, name=None):
        """
        Assign a driver profile to an image (image.conf). linuxmuster-tools
        regenerates the <image>.driverpostsync files.

        :param http_context: HttpContext
        :type http_context: HttpContext
        :param name: Name of the driver profile
        :type name: string
        :return: {'profile', 'image'}
        :rtype: dict
        """

        image = http_context.json_body().get('image', '')
        return self._lmnapi('assign_driver_profile_image', name, image)

    @delete(r'/api/lmn/linbo4/drivers/profiles/' + DRIVER_PROFILE + r'/image')
    @authorize('lm:linbo:drivers')
    @endpoint(api=True)
    def handle_api_unassign_driver_profile_image(self, http_context, name=None):
        """
        Remove the image assignment of a driver profile.

        :param http_context: HttpContext
        :type http_context: HttpContext
        :param name: Name of the driver profile
        :type name: string
        :return: {'profile', 'image'}
        :rtype: dict
        """

        return self._lmnapi('unassign_driver_profile_image', name)

    @delete(r'/api/lmn/linbo4/drivers/profiles/' + DRIVER_PROFILE)
    @authorize('lm:linbo:drivers')
    @endpoint(api=True)
    def handle_api_delete_driver_profile(self, http_context, name=None):
        """
        Delete a driver profile directory, driver payload included.

        :param http_context: HttpContext
        :type http_context: HttpContext
        :param name: Name of the driver profile
        :type name: string
        :return: {'deleted', 'name'}
        :rtype: dict
        """

        return self._lmnapi('delete_driver_profile', name)

    @get(r'/api/lmn/linbo4/drivers/inventory')
    @authorize('lm:linbo:drivers')
    @endpoint(api=True)
    def handle_api_driver_inventory(self, http_context):
        """
        List the hardware inventory of the clients of the active school, and
        for each client the driver profiles matching its model.

        :param http_context: HttpContext
        :type http_context: HttpContext
        :return: [{'hostname', 'room', 'group', 'dmi', 'capturedAt', 'profiles', ...}, ...]
        :rtype: list
        """

        school = self.context.schoolmgr.school
        inventory = self._lmnapi('list_driver_inventory', school)
        profiles = self._lmnapi('list_driver_profiles')
        return match_inventory(inventory, profiles)
