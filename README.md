# Quilo-Tablet
Turn your old android tablet into a customizable dashboard using python!

v0.3.0-alpha
Release - 29 June 2026
Third major update!
Remove HUGE amount of unused code,
Tweeked performance and did bug fixes.
Changed indefinite timer system to allow momentum building for studying.
You can now make the bootloader into a launcher using the intent_filters.xml, after replacing the android tablet's os launcher.


The whole program is ran by a "main loader" that is created by turning a python program, that uses kivy library, into an apk using buildozer.
Currently works solely for amazon fire tablets.
To run: build the apk using buildozer.spec.ini and buildozer (I used google colab), install it in the fire tablet, and put brain.py in the directory: /sdcard/Quilo/brain.py
THE APK IS PROGRAMMED TO BE A LAUNCHER!!
I stripped down pretty much every amazon services and unnecessary stuff in the tablet using Fire tool and kept only very important ones. This made the tablet run way smoother and cleared enough resources to let brain.py run smoothly. I even deleted the amazon fire launcher. So it is a must that the apk is installed first before the tablet is stripped of its services otherwise it may cause a soft-brick. The apk will run automatically and started since it will tell the device that it is a launcher.
