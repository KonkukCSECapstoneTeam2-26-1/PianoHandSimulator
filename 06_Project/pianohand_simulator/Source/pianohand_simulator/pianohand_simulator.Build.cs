// Copyright Epic Games, Inc. All Rights Reserved.

using UnrealBuildTool;

public class pianohand_simulator : ModuleRules
{
	public pianohand_simulator(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PublicDependencyModuleNames.AddRange(new string[]
		{
			"Core",
			"CoreUObject",
			"Engine",
			"InputCore",
			"EnhancedInput",
			// song director: finds the song assets (UPianoSongAsset) at Play
			"AssetRegistry",
			// song director: the song list in Play
			"Slate",
			"SlateCore"
		});

		// Custom GPU skinning pipeline (global compute shaders, RDG, readback)
		PrivateDependencyModuleNames.AddRange(new string[]
		{
			"RenderCore",
			"RHI",
			"Renderer",
			"Projects",
			// 04_Flesh adapter: IDataflowGeometryCachable (Flesh surface positions for a render mesh)
			"DataflowSimulation",
			// 04_Flesh adapter: evaluate the Flesh surface bindings ourselves (cached evaluator, parallel)
			"ChaosFleshEngine",
			"ChaosFlesh",
			"Chaos",
			"ChaosCore"
		});
	}
}
