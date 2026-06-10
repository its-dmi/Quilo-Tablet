import os
from kivy.app import App
from kivy.uix.label import Label
from kivy.uix.boxlayout import BoxLayout
from kivy.logger import Logger
from kivy.utils import platform
from kivy.clock import Clock
from kivy.core.window import Window

class QuiloShell(App):

    def build(self):
        # Start with a loading screen — we can't do anything until permissions are confirmed
        self.root_layout = BoxLayout()
        self.status_label = Label(text="Initializing Quilo...\nRequesting permissions...")
        self.root_layout.add_widget(self.status_label)

        if platform == 'android':
            from android.permissions import request_permissions, Permission, check_permission
            
            # Check if we already have permission (e.g. on relaunch)
            # If so, skip the dialog and go straight to loading
            if check_permission(Permission.READ_EXTERNAL_STORAGE) and \
               check_permission(Permission.WRITE_EXTERNAL_STORAGE):
                Logger.info("Quilo: Permissions already granted, loading brain...")
                Clock.schedule_once(lambda dt: self._try_load_brain(), 0.5)
            else:
                # Request and provide a CALLBACK — this is the critical fix
                request_permissions(
                    [Permission.READ_EXTERNAL_STORAGE, Permission.WRITE_EXTERNAL_STORAGE],
                    self._on_permissions_result  # <-- runs AFTER user taps Allow/Deny
                )
        else:
            # Running on desktop for testing
            Clock.schedule_once(lambda dt: self._try_load_brain(), 0.5)

        return self.root_layout

    def _on_permissions_result(self, permissions, grant_results):
        """Called by Android AFTER the user responds to the permission dialog."""
        Logger.info(f"Quilo: Permission results: {list(zip(permissions, grant_results))}")
        
        if all(grant_results):
            Logger.info("Quilo: All permissions granted!")
            self._try_load_brain()
        else:
            Logger.error("Quilo: Storage permission DENIED by user.")
            self._set_status("Permission Denied.\nCannot read brain.py from storage.\n\nGrant storage permission\nand restart the launcher.")

    def _try_load_brain(self):
        """Safely attempt to find and load brain.py now that we have permissions."""
        candidates = [
            "/sdcard/Quilo/brain.py",
            "/storage/emulated/0/Quilo/brain.py",
        ]
        
        brain_path = None
        for path in candidates:
            Logger.info(f"Quilo: Checking path: {path}")
            if os.path.exists(path):
                brain_path = path
                Logger.info(f"Quilo: Found brain at: {path}")
                break
        
        if brain_path is None:
            self._set_status(
                "Portal Active — Brain NOT Found\n\n"
                "Push brain.py using:\n"
                "adb push brain.py /sdcard/Quilo/brain.py"
            )
            return

        self._load_brain(brain_path)

    def _load_brain(self, brain_path):
        """Execute brain.py and swap in its widget."""
        try:
            with open(brain_path, "r") as f:
                code = f.read()
            
            brain_scope = {}
            exec(code, brain_scope)
            
            if 'get_main_widget' not in brain_scope:
                self._set_status("Error: brain.py has no get_main_widget() function.")
                return
            
            widget = brain_scope['get_main_widget']()
            
            # Swap out the loading screen for the real brain UI
            self.root_layout.clear_widgets()
            self.root_layout.add_widget(widget)
            Window.canvas.ask_update()
            self.root_layout.canvas.ask_update()
            Logger.info("Quilo: Brain loaded successfully!")

        except Exception as e:
            Logger.error(f"Quilo: Brain Crash: {str(e)}")
            self._set_status(f"Brain Error:\n{str(e)}")

    def _set_status(self, message):
        """Update the status label safely."""
        self.status_label.text = message

if __name__ == "__main__":
    QuiloShell().run()