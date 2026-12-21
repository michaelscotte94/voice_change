# US Voice for Calls

Speak in English. The other person hears a natural US voice.

This app is built for this Windows PC. It listens to your microphone, rewrites what you said in a US voice, and sends that audio to a virtual microphone you can pick in Google Meet, Zoom, Teams, and similar apps.

## Why this approach

A local speech-to-text + US text-to-speech pipeline is the simplest reliable way to get a real US accent on this computer.

- You said a natural US-sounding voice is fine, even if it is not identical to your own voice.
- Your current accent is African English, and the target is US English.
- Cloud accent tools that keep your exact voice are mostly enterprise products, not a simple personal API key.
- Your RTX 3060 can run the local models. After setup, daily use does not need an API key.

There is a short delay, usually around half a second to a couple of seconds, because the app waits for a short phrase, then speaks it in the US voice.

## One-time setup

1. Double-click `Install.bat`.
2. If Windows asks for permission to install VB-CABLE, click **Yes**.
   If that prompt does not appear, right-click `drivers\VBCABLE\VBCABLE_Setup_x64.exe`, choose **Run as administrator**, click **Install Driver**, then reboot.
3. Reboot if the installer asks you to.
4. Optional but recommended: update the NVIDIA driver from [nvidia.com/Download](https://www.nvidia.com/Download/index.aspx), reboot, then run `Install.bat` again. The current driver on this PC is old, so the first install may use the CPU until the driver is updated.

The installer will:

- Install Python 3.12 if needed
- Create a local environment in this folder
- Download the speech models on first launch
- Download VB-CABLE, the free virtual audio cable
- Put a **US Voice for Calls** shortcut on your desktop

VB-CABLE is donationware from VB-Audio. If it helps you, consider donating at [vb-audio.com/Cable](https://vb-audio.com/Cable/).

## Daily use

1. Open **US Voice for Calls**.
2. Choose your Jabra microphone.
3. Choose a US voice.
4. Click **Test my voice**, say one sentence, then pause. You should hear the US voice in your headphones.
5. Click **Start**. The button should turn red and say **Stop**.
6. In Google Meet, open audio settings and set:
   - Microphone = **CABLE Output (VB-Audio Virtual Cable)**
   - Speakers = **Speaker (Jabra Evolve2 30 SE)**
7. Do **not** set Meet speakers to **CABLE In 16ch** or **CABLE Input**. That sends the call audio into the virtual cable instead of your headset.
8. Wear the Jabra headset. Leave the app running during the call.
9. Click **Stop** when the call ends.

You will still hear your own original voice in the Jabra headset. That is normal. The other person hears the converted US voice. Use **Test my voice** to hear the converted voice yourself.

## If something is silent

- Meet must use **CABLE Output**, not your Jabra mic and not CABLE Input.
- Meet speakers must be the Jabra, not any CABLE device.
- The app must be on **Start/Stop = Stop** (live). If the button still says Start, conversion is off.
- Windows microphone privacy must allow desktop apps to use the microphone: Settings → Privacy → Microphone.
- If speakers go silent after installing VB-CABLE, Windows may have switched the default output to CABLE Input. Set the default output back to your Jabra or speakers.
- Click **Refresh microphones** after plugging the headset in.

## First launch

The first open can take a few minutes while models download. Later launches are faster.
