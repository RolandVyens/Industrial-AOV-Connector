# This page will tell you the advanced functions
### **Advanced content**
<img width="246" alt="advanced_mode_simple" src="https://github.com/user-attachments/assets/42ba84fc-4f39-4c9d-a890-b028c910fd01" />

1. **Use Advanced Mode**: 

    This will bring the addon into advanced mode, ignore "Main Config" used by basic mode, expose more custom controls. 
2. **EXR Codec**:

    This Controls which codec will be used for each output class. 

    | **Label** | **Description**                                                                                                                                             |
    |-----------|-------------------------------------------------------------------------------------------------------------------------------------------------------------|
    | ZIP       | Lossless. Provides decently high compression rate, also playbacks fast. The balanced choice.                                                               |
    | PIZ       | Lossless. Compression rate is the highest for grainy images, but slower to read than other lossless methods.                                               |
    | RLE       | Lossless. Fastest for read & write, but significantly larger than other lossless methods.                                                                  |
    | ZIPS      | Lossless. Provides identical compression rate with ZIP, but nearly 40% faster to playback in Nuke (tested by me with a decent machine). The recommended method. |
    | PXR24     | Lossy. Compresses 32-bit to 24-bit, leaving 16-bit and 8-bit untouched. Not suitable for Cryptomatte but may be used with other types of data to reduce file size. |
    | DWAA      | Lossy. Small.                                                                                                                                              |
    | DWAB      | Lossy. Small.                                                                                                                                              |
    | NONE      | No compression.                                                                                                                                           |

    - Note that Cryptomatte exr can only use lossless compression methods.
3. **Independent DATA Layer Config**:

    **Core function** to output data passes more flexible for advanced compositing, will need a whole chapter to explain. 
---
### **Independent DATA Layer**
<img width="227" alt="independent_data_layer" src="https://github.com/user-attachments/assets/5a197960-a39e-4bdb-a4eb-de761e92fe09" />

By turning on **`Use Independent DATA Layer`**, the usual viewlayers no longer generate **DATA** outputs. You'll need to output DATA from data layers. The addon recognize data layer by naming (`"-_-exP_"`, `"_DATA"` in the begining and end of a viewlayer's name), and supports multiple data layers. 

In some situations, you might want to use Independent DATA Layer. **For example**, your scene has a volume fog that covers everything, when you output depth/position or other data channels, it causes unfixable noise. So now you can use a Independent DATA Layer, hide that volume object using collection, the datas from this layer will no-longer have noise. 

#### Manual DATA Layer Setup (6.0.0)

Enable **Advanced** and **Use Independent DATA Layer**. Choose a material and the settings to apply, then click **Setup All DATA Layers** or **Update Current Viewlayer** in the DATA box. Neither action builds compositor nodes. The main Cook and Update buttons do not run DATA setup.

- **All** creates missing pairs and updates matching DATA layers, including those from older projects and sources disabled for rendering. **Current** works from either side of a pair. Both restore the active layer.
- A new layer starts as a copy of its source. Unchecked options leave the copied or existing settings alone. Unchecking an option later does not undo an earlier setup.
- A dedicated layer without a matching source is skipped. If a source is renamed, select its original DATA layer and use **Update Current Viewlayer** to confirm the pairing.
- **Sync Collection Visibility** copies exclusion, holdout, indirect-only and viewport hiding down the collection tree. Turn it off to keep custom exclusions, such as fog.
- **Auto Material Override** uses the material selected above. **Auto Create AOVs** maintains Pref and the selected AA depth and position passes. Other AOVs are retained.
- Creating or setting up a DATA layer disables Volumes and volume passes even when pass optimization is off. The layer uses a shared black World override from the bundled World--exP preset, with zero background strength, no volume connection and no light group. The scene World and regular layer overrides stay unchanged. Use a surface-only material override for mesh shaders that contain volumes.
- **Optimize Render Passes** removes DATA light groups, disables redundant shading passes, denoising and native Deep, and follows the Cryptomatte routing setting. Combined and technical passes are retained. Denoising data is retained for Artistic Depth if present.
- **Override Samples** defaults to 10. The existing sample override in add-on preferences can still replace this value during Cook.

#### Other DATA tools

1. **`Make A DATA Layer` button**

    Open the menu to create a blank layer, copy the current layer or add missing DATA layers without applying setup settings.

2. **`Create DATA Layers for All View Layers`**

    Copy each regular view layer in the current scene, including layers disabled for rendering. For example, `fg` creates `-_-exP_fg_DATA`. Existing matching layers are skipped, so you can run this again after adding more view layers. The original active layer is restored. Apply material overrides and run Cook Nodetree separately.

3. **`Convert To DATA Layer` button**

    Convert current viewlayer to a DATA layer, by adding `"-_-exP_"`, `"_DATA"` to the begining and end of the viewlayer's name.
4. **DATA Layer Material Override**

    Using this function, we can set **pre-made AOV material** as current layer's material override, automatically setup AOV outputs which you've chosen. Now there are 4 AOV outputs you can use: Antialiased Pworld, Pref, Depth/z, and fake DEEP.

   **EX**: To properly use Pref, turn on **`rest position`** under the desired mesh's shape key section

5. **DEEP From Image Z**:

    This uses a 1/z convertion that converts depth to nuke style depth, which can be directly used in `Deep From Image` node, but now because the antialias, it doesn't work on edge. 
