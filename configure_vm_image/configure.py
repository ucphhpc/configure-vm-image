import os
import time
from os.path import join, realpath

from configure_vm_image.common.codes import (
    CONFIGURE_IMAGE_ERROR,
    CONFIGURE_IMAGE_ERROR_MSG,
    PATH_CREATE_ERROR,
    PATH_CREATE_ERROR_MSG,
    PATH_NOT_FOUND_ERROR,
    PATH_NOT_FOUND_ERROR_MSG,
    RESET_IMAGE_ERROR,
    RESET_IMAGE_ERROR_MSG,
    SUCCESS,
)
from configure_vm_image.common.defaults import (
    CLOUD_INIT_DIR,
    CONFIGURE_VM_MACHINE,
    CONFIGURE_VM_MEMORY,
    CONFIGURE_VM_VCPUS,
    CPU_ARCHITECTURE,
    RES_DIR,
    TMP_DIR,
    VM_ORCHESTRATOR_LIBVIRT_PROVIDER,
)
from configure_vm_image.common.utils import transform_str_to_dict
from configure_vm_image.utils.io import exists, load, makedirs, which
from configure_vm_image.utils.job import run


def discover_create_iso_command():
    """Discovers the command to generate an iso on the system"""
    if os.uname().sysname == "Darwin":
        create_iso_command = "mkisofs"
    else:
        create_iso_command = "genisoimage"
    if not which(create_iso_command):
        raise FileNotFoundError(
            "Failed to find the {} command on the system. Please ensure that it is installed".format(
                create_iso_command
            )
        )
    return create_iso_command


def create_cloud_init_disk(
    output_path,
    user_data_path=None,
    meta_data_path=None,
    vendor_data_path=None,
    network_config_path=None,
):
    # Generated the configuration iso image
    # Notice that we label the iso cidata to ensure that cloud-init
    # recognizes the disk as a configuration disk
    create_iso_command = discover_create_iso_command()
    cloud_init_command = [
        create_iso_command,
        "-output",
        output_path,
        "-V",
        "cidata",
        "--joliet",
        "--rock",
    ]

    if user_data_path:
        cloud_init_command.append(user_data_path)
    if meta_data_path:
        cloud_init_command.append(meta_data_path)
    if vendor_data_path:
        cloud_init_command.append(vendor_data_path)
    if network_config_path:
        cloud_init_command.append(network_config_path)
    success, result = run(cloud_init_command)
    if not success:
        return PATH_CREATE_ERROR, PATH_CREATE_ERROR_MSG.format(
            output_path, result["error"]
        )
    return True, result["output"]


def virt_customize(image_path, commands_from_file):
    if not exists(image_path):
        return PATH_NOT_FOUND_ERROR, PATH_NOT_FOUND_ERROR_MSG.format(
            image_path, "could not find the image path to customize"
        )

    if not exists(commands_from_file):
        return PATH_NOT_FOUND_ERROR, PATH_NOT_FOUND_ERROR_MSG.format(
            commands_from_file,
            "could not find the commands file to customize the image with",
        )

    # Run the virt-customize command
    virt_customize_command = [
        "virt-customize",
        "-a",
        image_path,
        "--commands-from-file",
        commands_from_file,
    ]
    result = run(virt_customize_command)
    if result["returncode"] != "0":
        return CONFIGURE_IMAGE_ERROR, CONFIGURE_IMAGE_ERROR_MSG.format(
            image_path, result["error"]
        )

    return result, None


def generate_image_configuration(
    output_path,
    user_data_path=None,
    meta_data_path=None,
    vendor_data_path=None,
    network_config_path=None,
):
    return create_cloud_init_disk(
        output_path,
        user_data_path=user_data_path,
        meta_data_path=meta_data_path,
        vendor_data_path=vendor_data_path,
        network_config_path=network_config_path,
    )


def discover_vm_orchestrator(orchestrator=None):
    """Discovers the vm orchestrator command line tool on the system"""
    if orchestrator is None:
        orchestrator = VM_ORCHESTRATOR_LIBVIRT_PROVIDER

    if not which(orchestrator):
        raise FileNotFoundError(
            "Failed to find the {} command on the system. Please ensure that it is installed".format(
                orchestrator
            )
        )
    return orchestrator


def prepare_vm_orchestrator_args(
    orchestrator, orchestrator_args=None, vm_orchestrator_kwargs=None
):
    prepared_orchestrator_args = []
    if orchestrator == VM_ORCHESTRATOR_LIBVIRT_PROVIDER:
        prepared_orchestrator_args.extend(["instance", "create"])
        if orchestrator_args is not None and isinstance(
            orchestrator_args, list
        ):
            prepared_orchestrator_args.extend(orchestrator_args)

        if vm_orchestrator_kwargs is not None and isinstance(
            vm_orchestrator_kwargs, dict
        ):
            for key, value in vm_orchestrator_kwargs.items():
                if key:
                    prepared_key = "--{}".format(key)
                if key and value:
                    prepared_orchestrator_args.extend([prepared_key, value])
                elif key and not value:
                    prepared_orchestrator_args.append(prepared_key)
                elif value and not key:
                    prepared_orchestrator_args.append(value)
    return prepared_orchestrator_args


async def configure_vm(
    vm_orchestrator,
    vm_orchestrator_args=None,
    template_path=None,
    template_kwargs=None,
):
    """This launches a subprocess that configures the VM image on boot."""
    create_command = [vm_orchestrator]

    if vm_orchestrator_args and isinstance(vm_orchestrator_args, list):
        create_command.extend(vm_orchestrator_args)

    if template_path is not None and isinstance(template_path, str):
        create_command.extend(["--template-path", template_path])

    if template_kwargs is not None and isinstance(template_kwargs, dict):
        create_command.extend(["--extra-template-path-values"])
        create_command.append(
            ",".join(
                [f"{key}={value}" for key, value in template_kwargs.items()]
            )
        )

    create_success, create_result = run(create_command, output_format="json")
    if not create_success:
        return False, create_result["error"]

    if not isinstance(create_result, dict):
        return False, create_result

    if create_result.get("error"):
        return False, create_result["error"]

    if "output" in create_result and not create_result["output"]:
        return False, create_result["output"]

    if not isinstance(create_result["output"], dict):
        return False, create_result["output"]

    if "instance" not in create_result["output"]:
        return False, create_result["output"]

    if not isinstance(create_result["output"]["instance"], dict):
        return False, create_result["output"]

    if "id" not in create_result["output"]["instance"]:
        return False, create_result["output"]["instance"]

    instance_id = create_result["output"]["instance"]["id"]
    start_command = [
        vm_orchestrator,
        "instance",
        "start",
        instance_id,
    ]
    start_success, start_result = run(start_command, output_format="json")
    if not start_success:
        return False, start_result["error"]
    return instance_id, start_result["output"]


async def configure_image(vm_orchestrator, **kwargs):
    """Configures the image using the configuration path"""
    configure_result, configure_msg = await configure_vm(
        vm_orchestrator, **kwargs
    )
    if not configure_result:
        return False, configure_msg
    return configure_result, configure_msg


def finished_configure(configure_vm_log_path, line_finished_markers=None):
    """Waits for the configuration process to finish"""

    # Wait for the configuration process to finish
    if not exists(configure_vm_log_path):
        return False

    if line_finished_markers is None:
        line_finished_markers = []

    finished = False
    while not finished:
        content = load(configure_vm_log_path, readlines=True)
        if content and isinstance(content, (list, set, tuple)):
            for line in content:
                found_markers = [
                    marker for marker in line_finished_markers if marker in line
                ]
                if len(found_markers) == len(line_finished_markers):
                    finished = True
    return finished


def vm_action(action, name, *args, **kwargs):
    vm_orchestrator = discover_vm_orchestrator()
    command = [vm_orchestrator, "instance", action, name, *args]
    for key, value in kwargs.items():
        if key and value:
            command.extend([key, value])
        elif key and not value:
            command.append(key)
        elif value and not key:
            command.append(value)
    success, result = run(command, output_format="json")
    if not success:
        return False, result["error"]
    return True, result["output"]


def wait_for_vm_shutdown(name, attempts=30):
    """Waits for the VM to be shutdown"""
    attempt = 0
    while attempt < attempts:
        found, result = vm_action("show", name)
        if found:
            instance = result.get("instance", {})
            state = instance.get("state", "")
            if state == "shut off":
                return True, f"VM: {name} was successfully shutdown"
        else:
            return True, f"VM: {name} was is already removed"
        time.sleep(1)
        attempt += 1
    return False, f"Failed to wait for the shutdown of VM: {name}"


def wait_for_vm_removed(name, attempts=30):
    """Waits for the VM to be removed"""
    attempt = 0
    msg = ""
    while attempt < attempts:
        found, msg = vm_action("show", name)
        if not found:
            return True, f"VM: {name} was sucessfully removed"
        time.sleep(1)
        attempt += 1
    if not msg:
        msg = f"Failed to wait for the removal of VM: {name}"
    return False, msg


def reset_image(image, reset_operations=None, verbose=False):
    """Resets the image such that it is ready to be started
    in production"""
    # Ensure that the virt-sysprep doesn't try to use libvirt
    # but qemu instead
    # LIBGUESTFS_BACKEND=direct
    reset_command = ["virt-sysprep", "-a", image]
    if reset_operations:
        reset_command.extend(["--operations", reset_operations])
    if verbose:
        reset_command.append("--verbose")
    success, result = run(reset_command)
    if not success:
        return False, result["error"]
    return True, result["output"]


async def configure_vm_image(
    image_path,
    image_format=None,
    user_data_path=join(CLOUD_INIT_DIR, "user-data"),
    meta_data_path=join(CLOUD_INIT_DIR, "meta-data"),
    vendor_data_path=join(CLOUD_INIT_DIR, "vendor-data"),
    network_config_path=join(CLOUD_INIT_DIR, "network-config"),
    cloud_init_iso_output_path=join(CLOUD_INIT_DIR, "cidata.iso"),
    configure_vm_name="configure-vm-image",
    configure_vm_log_path=join(TMP_DIR, "configure-vm.log"),
    configure_vm_template_path=join(RES_DIR, "configure-vm-template.xml.j2"),
    configure_vm_template_values=None,
    configure_vm_orchestrator=VM_ORCHESTRATOR_LIBVIRT_PROVIDER,
    configure_vm_remove_options=None,
    reset_operations="defaults,-ssh-userdir",
    verbose=False,
):
    response = {}
    verbose_outputs = []

    # Expand the paths to their absolutes
    user_data_path = realpath(user_data_path)
    meta_data_path = realpath(meta_data_path)
    vendor_data_path = realpath(vendor_data_path)
    network_config_path = realpath(network_config_path)
    cloud_init_iso_output_path = realpath(cloud_init_iso_output_path)
    configure_vm_log_path = realpath(configure_vm_log_path)
    configure_vm_template_path = realpath(configure_vm_template_path)

    if verbose:
        verbose_outputs.extend(
            [
                "Using the following paths to configure the given image",
                "Cloud-init data configuration path: {}".format(user_data_path),
                "Cloud-init meta data configuration path: {}".format(
                    meta_data_path
                ),
                "Cloud-init vendor data configuration path: {}".format(
                    vendor_data_path
                ),
                "Cloud-init network configuration path: {}".format(
                    network_config_path
                ),
                "Cloud-init output iso path: {}".format(
                    cloud_init_iso_output_path
                ),
                "Configure VM log path: {}".format(configure_vm_log_path),
                "Configure VM template path: {}".format(
                    configure_vm_template_path
                ),
            ]
        )
        response["verbose_outputs"] = verbose_outputs

    if configure_vm_template_path is not None:
        if not exists(configure_vm_template_path):
            response["msg"] = PATH_NOT_FOUND_ERROR_MSG.format(
                configure_vm_template_path,
                "could not find the VM template configuration file",
            )
            response["verbose_outputs"] = verbose_outputs
            return PATH_NOT_FOUND_ERROR, response

    if configure_vm_template_values is None:
        configure_vm_template_values = {}

    if isinstance(configure_vm_template_values, str):
        configure_vm_template_values = transform_str_to_dict(
            configure_vm_template_values
        )

    # Ensure that the image to configure exists
    if not exists(image_path):
        response["msg"] = PATH_NOT_FOUND_ERROR_MSG.format(
            image_path, "could not find the image to configure"
        )
        response["verbose_outputs"] = verbose_outputs
        return PATH_NOT_FOUND_ERROR, response

    if not image_format:
        image_format = os.path.splitext(image_path)[1].replace(".", "")
        if verbose:
            verbose_outputs.append(
                "Automatically discovered image format: {} to configure the disk image".format(
                    image_format
                )
            )

    # Ensure that the required output directories exists
    cidata_iso_dir = os.path.dirname(cloud_init_iso_output_path)
    for d in [cidata_iso_dir]:
        if not exists(d):
            created = makedirs(d)
            if not created:
                response["msg"] = PATH_CREATE_ERROR_MSG.format(d)
                response["verbose_outputs"] = verbose_outputs
                return PATH_CREATE_ERROR, response

    if not exists(user_data_path):
        verbose_outputs.append(
            PATH_NOT_FOUND_ERROR_MSG.format(
                user_data_path,
                "could not find the user-data configuration file, continuing without it",
            )
        )
        user_data_path = None

    if not exists(meta_data_path):
        verbose_outputs.append(
            PATH_NOT_FOUND_ERROR_MSG.format(
                meta_data_path,
                "could not find the meta-data configuration file, continuing without it",
            )
        )
        meta_data_path = None

    if not exists(vendor_data_path):
        verbose_outputs.append(
            PATH_NOT_FOUND_ERROR_MSG.format(
                vendor_data_path,
                "could not find the vendor-data configuration file, continuing without it",
            )
        )
        vendor_data_path = None

    if not exists(network_config_path):
        verbose_outputs.append(
            PATH_NOT_FOUND_ERROR_MSG.format(
                network_config_path,
                "could not find the network-config configuration file, continuing without it",
            )
        )
        network_config_path = None
    if verbose:
        verbose_outputs.append(
            "Generating the cloud-init iso image at: {}".format(
                cloud_init_iso_output_path
            )
        )

    if (
        user_data_path
        or meta_data_path
        or vendor_data_path
        or network_config_path
    ):
        generated_result, generated_msg = generate_image_configuration(
            cloud_init_iso_output_path,
            user_data_path=user_data_path,
            meta_data_path=meta_data_path,
            vendor_data_path=vendor_data_path,
            network_config_path=network_config_path,
        )
        if verbose and generated_msg:
            verbose_outputs.append(generated_msg)
        if not generated_result:
            response["msg"] = generated_msg
            response["verbose_outputs"] = verbose_outputs
            return generated_result, response

    if not exists(os.path.dirname(configure_vm_log_path)):
        created = makedirs(os.path.dirname(configure_vm_log_path))
        if not created:
            response["msg"] = PATH_CREATE_ERROR_MSG.format(
                os.path.dirname(configure_vm_log_path)
            )
            response["verbose_outputs"] = verbose_outputs
            return PATH_CREATE_ERROR, response

    incrementer = 0
    while exists(configure_vm_log_path):
        if incrementer == 0:
            if verbose:
                verbose_outputs.append(
                    f"The configuring log file: {configure_vm_log_path} already exists, increasing the designated file name"
                )
            configure_vm_log_path = f"{configure_vm_log_path}.%s" % incrementer
        else:
            file_increment = os.path.splitext(configure_vm_log_path)[1]
            configure_vm_log_path = configure_vm_log_path.replace(
                file_increment, f".{incrementer + 1}"
            )
        incrementer += 1
    if verbose:
        verbose_outputs.append(
            f"Generated new log file path: {configure_vm_log_path}"
        )
        verbose_outputs.append(
            f"Using the VM template description: {configure_vm_template_path}"
        )

    # TODO, these do not validate the template values correctly
    # Ensure that the required template values are set for the cloud-init iso image
    # and for the VM log file that is monitored to tell when the configuration process is finished
    if "num_vcpus" not in configure_vm_template_values:
        configure_vm_template_values["num_vcpus"] = CONFIGURE_VM_VCPUS
    if "memory_size" not in configure_vm_template_values:
        configure_vm_template_values["memory_size"] = CONFIGURE_VM_MEMORY
    if "cpu_architecture" not in configure_vm_template_values:
        configure_vm_template_values["cpu_architecture"] = CPU_ARCHITECTURE
    if "machine" not in configure_vm_template_values:
        configure_vm_template_values["machine"] = CONFIGURE_VM_MACHINE

    # Only add the cd_iso_path to the template values if the cloud-init iso image has been generated
    if exists(cloud_init_iso_output_path):
        if "cd_iso_path" not in configure_vm_template_values:
            configure_vm_template_values["cd_iso_path"] = (
                cloud_init_iso_output_path
            )
    if "configure_vm_log_path" not in configure_vm_template_values:
        configure_vm_template_values["configure_vm_log_path"] = (
            configure_vm_log_path
        )

    # Prepare the orchestrator
    vm_orchestrator = discover_vm_orchestrator(
        orchestrator=configure_vm_orchestrator
    )

    vm_orchestrator_args = prepare_vm_orchestrator_args(
        vm_orchestrator, orchestrator_args=[configure_vm_name, image_path]
    )

    configured_id, configured_msg = await configure_image(
        vm_orchestrator,
        vm_orchestrator_args=vm_orchestrator_args,
        template_path=configure_vm_template_path,
        template_kwargs=configure_vm_template_values,
    )
    if verbose:
        verbose_outputs.append(configured_msg)
    if not configured_id:
        response["msg"] = CONFIGURE_IMAGE_ERROR_MSG.format(
            image_path, "failed to configure image"
        )
        response["verbose_outputs"] = verbose_outputs
        return CONFIGURE_IMAGE_ERROR, response

    if verbose:
        verbose_outputs.append(
            "Waiting for the configuration process to finish"
        )

    if not exists(configure_vm_log_path):
        response["msg"] = PATH_NOT_FOUND_ERROR_MSG.format(
            configure_vm_log_path,
            "Failed to find the log file that is used for monitored the configuration process",
        )
        return PATH_NOT_FOUND_ERROR, response

    if exists(cloud_init_iso_output_path):
        # Expect cloud-init to run
        finished = finished_configure(
            configure_vm_log_path,
            line_finished_markers=["Cloud-init v", "finished at"],
        )
    else:
        # Just expect a normal boot
        finished = finished_configure(
            configure_vm_log_path,
            line_finished_markers=["Activate the web console with:"],
        )
    if not finished:
        response["msg"] = "Failed to finish configuring the image"
        response["verbose_outputs"] = verbose_outputs
        return CONFIGURE_IMAGE_ERROR, response
    if verbose:
        verbose_outputs.append(
            f"Finished configuring the image in the instance: {configured_id}"
        )

    shutdown, shutdown_msg = vm_action("stop", configured_id)
    if not shutdown:
        response["msg"] = (
            f"Failed to shutdown the VM: {configured_id} after configuration: {shutdown_msg}"
        )
        response["verbose_outputs"] = verbose_outputs
        return CONFIGURE_IMAGE_ERROR, response

    shutdowned, shutdowned_msg = wait_for_vm_shutdown(configured_id)
    if not shutdowned:
        response["msg"] = (
            f"Failed to wait for the shutdown of VM: {configured_id} after configuration: {shutdowned_msg}"
        )
        response["verbose_outputs"] = verbose_outputs
        return CONFIGURE_IMAGE_ERROR, response

    remove_args = []
    if configure_vm_remove_options is not None:
        user_options = configure_vm_remove_options.split()
        # https://github.com/rasmunk/libvirt_provider/blob/b90780f23aaa8f86ef1dc3142f996e7e6b30c0c3/libvirt_provider/cli/parsers/instance.py#L189
        remove_args = ["--flags"] + user_options
    if verbose:
        verbose_outputs.append(
            f"Using the configure vm removal options: {remove_args}"
        )

    remove, remove_msg = vm_action("remove", configured_id, *remove_args)
    if not remove:
        response["msg"] = (
            f"Failed to remove the VM: {configured_id} after configuration: {remove_msg} with options: {remove_args}"
        )
        response["verbose_outputs"] = verbose_outputs
        return CONFIGURE_IMAGE_ERROR, response

    removed, removed_msg = wait_for_vm_removed(configured_id)
    if not removed:
        response["msg"] = (
            f"Failed to wait for the removal of VM: {configured_id} after the configuration was applied: {removed_msg}"
        )
        response["verbose_outputs"] = verbose_outputs
        return CONFIGURE_IMAGE_ERROR, response
    if verbose:
        verbose_outputs.append(
            f"Removed the VM: {configured_id} after configuration: {removed_msg}"
        )

    reset_success, reset_results = reset_image(
        image_path, reset_operations=reset_operations, verbose=verbose
    )
    if verbose:
        verbose_outputs.append(reset_results)
    if not reset_success:
        response["msg"] = RESET_IMAGE_ERROR_MSG.format(
            reset_results, "failed to reset image"
        )
        response["verbose_outputs"] = verbose_outputs
        return RESET_IMAGE_ERROR, response
    response["msg"] = "Succesfully configured image: {}".format(image_path)
    return SUCCESS, response
