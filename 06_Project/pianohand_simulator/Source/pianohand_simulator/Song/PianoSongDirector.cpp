#include "PianoSongDirector.h"
#include "PianoSongAsset.h"
#include "../Motion/PianoHandWristMotionComponent.h"
#include "../Piano/PianoKeyboardActor.h"

#include "Animation/AnimSequence.h"
#include "Animation/AnimSingleNodeInstance.h"
#include "AssetRegistry/AssetRegistryModule.h"
#include "Components/AudioComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "Kismet/GameplayStatics.h"
#include "Sound/SoundBase.h"
#include "Styling/CoreStyle.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/SWeakWidget.h"
#include "Widgets/Text/STextBlock.h"

DEFINE_LOG_CATEGORY_STATIC(LogPianoSong, Log, All);

namespace
{
	// survives the level restart of N and is set by the editor menu before Play (same process)
	FString GNextSong;

	void SetAnim(AActor* Actor, UAnimSequence* Anim)
	{
		if (!Actor || !Anim)
		{
			return;
		}
		TArray<USkeletalMeshComponent*> Meshes;
		Actor->GetComponents(Meshes);
		for (USkeletalMeshComponent* M : Meshes)
		{
			// AnimationData too: InitAnim (component initialisation) re-applies it
			M->AnimationData.AnimToPlay = Anim;
			M->AnimationData.bSavedLooping = true;
			M->AnimationData.bSavedPlaying = true;
			M->AnimationData.SavedPosition = 0.0f;
			M->PlayAnimation(Anim, true);
		}
	}

	void SetWristCsv(const TArray<TObjectPtr<AActor>>& Actors, const FString& Csv)
	{
		if (Csv.IsEmpty())
		{
			return;
		}
		for (AActor* A : Actors)
		{
			if (UPianoHandWristMotionComponent* W = A ? A->FindComponentByClass<UPianoHandWristMotionComponent>() : nullptr)
			{
				W->WristCsv = Csv;
				return;
			}
		}
	}
}

APianoSongDirector::APianoSongDirector()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickGroup = TG_PostUpdateWork;   // after the animation advanced this frame
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	Audio = CreateDefaultSubobject<UAudioComponent>(TEXT("Audio"));
	Audio->SetupAttachment(RootComponent);
	Audio->bAutoActivate = false;
	Audio->bAllowSpatialization = false;   // a recording, not a sound in the room
}

void APianoSongDirector::SetNextSong(const FString& SongId)
{
	GNextSong = SongId;
}

FString APianoSongDirector::GetNextSong()
{
	return GNextSong;
}

void APianoSongDirector::FindSongs()
{
	Songs.Reset();
	IAssetRegistry& Registry = FModuleManager::LoadModuleChecked<FAssetRegistryModule>(TEXT("AssetRegistry")).Get();
	FARFilter Filter;
	Filter.PackagePaths.Add(FName(*SongFolder));
	Filter.bRecursivePaths = true;
	Filter.ClassPaths.Add(UPianoSongAsset::StaticClass()->GetClassPathName());
	TArray<FAssetData> Found;
	Registry.GetAssets(Filter, Found);
	Found.Sort([](const FAssetData& A, const FAssetData& B) { return A.AssetName.LexicalLess(B.AssetName); });
	for (const FAssetData& D : Found)
	{
		if (UPianoSongAsset* S = Cast<UPianoSongAsset>(D.GetAsset()))
		{
			Songs.Add(S);
		}
	}
}

void APianoSongDirector::PostInitializeComponents()
{
	Super::PostInitializeComponents();
	UWorld* World = GetWorld();
	if (!World || !World->IsGameWorld())
	{
		return;
	}
	// before any BeginPlay: the keyboard and the wrist motion read their CSVs there
	FindSongs();
	if (Songs.Num() == 0)
	{
		UE_LOG(LogPianoSong, Warning, TEXT("[PianoSong] no song assets under %s - the level plays what it was set up with"), *SongFolder);
		return;
	}
	auto Find = [this](const FString& Id) -> UPianoSongAsset*
	{
		for (UPianoSongAsset* S : Songs)
		{
			if (S->GetSongId() == Id)
			{
				return S;
			}
		}
		return nullptr;
	};
	UPianoSongAsset* Song = !GNextSong.IsEmpty() ? Find(GNextSong) : nullptr;
	if (!Song && !GNextSong.IsEmpty())
	{
		UE_LOG(LogPianoSong, Warning, TEXT("[PianoSong] song '%s' not found"), *GNextSong);
	}
	if (!Song && !StartSong.IsEmpty())
	{
		Song = Find(StartSong);
	}
	ApplySong(Song ? Song : Songs[0].Get());
}

void APianoSongDirector::ApplySong(UPianoSongAsset* Song)
{
	Current = Song;
	for (AActor* A : RightHandActors)
	{
		SetAnim(A, Song->RightAnim);
	}
	for (AActor* A : LeftHandActors)
	{
		SetAnim(A, Song->LeftAnim);
	}
	SetWristCsv(RightHandActors, Song->RightWristCsv);
	SetWristCsv(LeftHandActors, Song->LeftWristCsv);
	if (Keyboard && !Song->FingeringCsv.IsEmpty())
	{
		Keyboard->FingeringCsv = Song->FingeringCsv;
	}
	Audio->SetSound(bPlayAudio ? Song->Audio.Get() : nullptr);
	Audio->SetVolumeMultiplier(Volume);
	bAudioStarted = false;
	bAudioPaused = false;
	LastAnimTime = -1.0;
	UE_LOG(LogPianoSong, Log, TEXT("[PianoSong] song %s (%s): right %s, left %s, keyboard %s, audio %s | %d songs: %s"),
		*Song->GetSongId(), *Song->DisplayName, *GetNameSafe(Song->RightAnim), *GetNameSafe(Song->LeftAnim), *Song->FingeringCsv,
		*GetNameSafe(Song->Audio), Songs.Num(), *FString::JoinBy(Songs, TEXT(", "), [](const UPianoSongAsset* S) { return S->GetSongId(); }));
}

void APianoSongDirector::BeginPlay()
{
	Super::BeginPlay();
	if (Current && GEngine)
	{
		const int32 Index = Songs.IndexOfByKey(Current);
		GEngine->AddOnScreenDebugMessage(int32(GetUniqueID()), 5.0f, FColor::White,
			FString::Printf(TEXT("Song %d/%d: %s  (%s = song list)"), Index + 1, Songs.Num(),
				Current->DisplayName.IsEmpty() ? *Current->GetSongId() : *Current->DisplayName, *SongListKey.ToString()));
	}
}

void APianoSongDirector::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	ShowSongList(false);   // the viewport outlives the level: take the list off it
	Super::EndPlay(EndPlayReason);
}

void APianoSongDirector::PlaySong(const FString& SongId)
{
	ShowSongList(false);
	GNextSong = SongId;
	UE_LOG(LogPianoSong, Log, TEXT("[PianoSong] song %s chosen - restarting the level"), *SongId);
	UGameplayStatics::OpenLevel(this, FName(*UGameplayStatics::GetCurrentLevelName(this, true)));
}

TSharedRef<SWidget> APianoSongDirector::BuildSongList()
{
	const FSlateFontInfo Title = FCoreStyle::GetDefaultFontStyle("Bold", 16);
	const FSlateFontInfo Item = FCoreStyle::GetDefaultFontStyle("Regular", 13);
	const FSlateFontInfo Small = FCoreStyle::GetDefaultFontStyle("Regular", 10);
	TSharedRef<SVerticalBox> Box = SNew(SVerticalBox)
		+ SVerticalBox::Slot().AutoHeight().Padding(4.0f, 0.0f, 4.0f, 10.0f)
		[
			SNew(STextBlock).Font(Title).ColorAndOpacity(FLinearColor::White).Text(FText::FromString(TEXT("Songs")))
		];

	TWeakObjectPtr<APianoSongDirector> WeakThis(this);
	for (int32 I = 0; I < Songs.Num(); ++I)
	{
		const UPianoSongAsset* S = Songs[I];
		const bool bCurrent = S == Current;
		const FString Id = S->GetSongId();
		const FString Name = S->DisplayName.IsEmpty() ? Id : S->DisplayName;
		const FString Info = FString::Printf(TEXT("%d:%02d  |  %d notes%s"), int32(S->LengthSeconds) / 60, int32(S->LengthSeconds) % 60,
			S->NoteCount, bCurrent ? TEXT("  |  playing") : TEXT(""));
		Box->AddSlot().AutoHeight().Padding(0.0f, 2.0f)
		[
			SNew(SButton)
			.IsFocusable(false)   // keys keep going to the game (Tab, M, P, ...)
			.ButtonColorAndOpacity(bCurrent ? FLinearColor(0.25f, 0.45f, 0.9f, 1.0f) : FLinearColor(0.18f, 0.18f, 0.2f, 1.0f))
			.OnClicked_Lambda([WeakThis, Id]()
			{
				if (APianoSongDirector* D = WeakThis.Get())
				{
					D->PlaySong(Id);
				}
				return FReply::Handled();
			})
			[
				SNew(SVerticalBox)
				+ SVerticalBox::Slot().AutoHeight()
				[
					SNew(STextBlock).Font(Item).ColorAndOpacity(FLinearColor::White).Text(FText::FromString(FString::Printf(TEXT("%d. %s"), I + 1, *Name)))
				]
				+ SVerticalBox::Slot().AutoHeight()
				[
					SNew(STextBlock).Font(Small).ColorAndOpacity(FLinearColor(0.75f, 0.75f, 0.78f, 1.0f)).Text(FText::FromString(Info))
				]
			]
		];
	}
	Box->AddSlot().AutoHeight().Padding(4.0f, 10.0f, 4.0f, 0.0f)
	[
		SNew(STextBlock).Font(Small).ColorAndOpacity(FLinearColor(0.75f, 0.75f, 0.78f, 1.0f))
		.Text(FText::FromString(FString::Printf(TEXT("Click a song: the scene restarts with it.  %s = close"), *SongListKey.ToString())))
	];

	return SNew(SBox)
		.HAlign(HAlign_Left)
		.VAlign(VAlign_Center)
		.Padding(FMargin(32.0f, 0.0f, 0.0f, 0.0f))
		[
			SNew(SBox)
			.WidthOverride(380.0f)
			[
				SNew(SBorder)
				.BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
				.BorderBackgroundColor(FLinearColor(0.0f, 0.0f, 0.0f, 0.72f))
				.Padding(16.0f)
				[
					Box
				]
			]
		];
}

void APianoSongDirector::ShowSongList(bool bShow)
{
	// this world's viewport (in Play-in-Editor GEngine->GameViewport is not the PIE window's)
	UGameViewportClient* Viewport = GetWorld() ? GetWorld()->GetGameViewport() : nullptr;
	APlayerController* PC = GetWorld() ? GetWorld()->GetFirstPlayerController() : nullptr;
	if (bShow == ListWidget.IsValid())
	{
		return;
	}
	if (!Viewport)
	{
		if (bShow)
		{
			UE_LOG(LogPianoSong, Warning, TEXT("[PianoSong] no game viewport - song list not shown"));
		}
		ListWidget.Reset();   // Play is ending: the viewport is gone with the list on it
		ListContent.Reset();
		return;
	}
	UE_LOG(LogPianoSong, Log, TEXT("[PianoSong] song list %s (%d songs)"), bShow ? TEXT("shown") : TEXT("hidden"), Songs.Num());
	if (bShow)
	{
		if (Songs.Num() == 0)
		{
			UE_LOG(LogPianoSong, Warning, TEXT("[PianoSong] no songs - PianoHand > Add song in the editor"));
			return;
		}
		ListContent = BuildSongList();
		ListWidget = SNew(SWeakWidget).PossiblyNullContent(ListContent);
		Viewport->AddViewportWidgetContent(ListWidget.ToSharedRef(), 100);
		if (PC)
		{
			FInputModeGameAndUI Mode;
			Mode.SetLockMouseToViewportBehavior(EMouseLockMode::DoNotLock);
			Mode.SetHideCursorDuringCapture(false);
			PC->SetInputMode(Mode);
			PC->SetShowMouseCursor(true);
		}
	}
	else
	{
		Viewport->RemoveViewportWidgetContent(ListWidget.ToSharedRef());
		ListWidget.Reset();
		ListContent.Reset();
		if (PC)
		{
			PC->SetInputMode(FInputModeGameOnly());
			PC->SetShowMouseCursor(false);
		}
	}
}

USkeletalMeshComponent* APianoSongDirector::ClockMesh() const
{
	for (AActor* A : RightHandActors)
	{
		if (USkeletalMeshComponent* M = A ? A->FindComponentByClass<USkeletalMeshComponent>() : nullptr)
		{
			return M;
		}
	}
	return nullptr;
}

void APianoSongDirector::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (APlayerController* PC = GetWorld() ? GetWorld()->GetFirstPlayerController() : nullptr)
	{
		if (SongListKey.IsValid() && PC->WasInputKeyJustPressed(SongListKey))
		{
			ShowSongList(!ListWidget.IsValid());
		}
	}

	// keep the sound on the right hand's animation clock (the clock the keyboard and the wrist motion follow too)
	USkeletalMeshComponent* Mesh = ClockMesh();
	UAnimSingleNodeInstance* Single = Mesh ? Mesh->GetSingleNodeInstance() : nullptr;
	if (!Single || !Audio->Sound)
	{
		return;
	}
	const double AnimTime = Single->GetCurrentTime();
	const bool bAdvancing = LastAnimTime < 0.0 || AnimTime != LastAnimTime;
	LastAnimTime = AnimTime;
	const double Now = GetWorld()->GetTimeSeconds();
	const double Want = AnimTime + AudioLeadSeconds;   // where the sound should be now

	if (!bAdvancing || !Single->IsPlaying())
	{
		if (bAudioStarted && !bAudioPaused)
		{
			Audio->SetPaused(true);
			bAudioPaused = true;
		}
		return;
	}
	if (Want < 0.0)
	{
		return;   // the sound starts a little later
	}
	const double Heard = Now - AudioStartWorldTime;
	if (!bAudioStarted || bAudioPaused || FMath::Abs(Heard - Want) > ResyncSeconds)
	{
		if (bAudioStarted && !bAudioPaused)
		{
			UE_LOG(LogPianoSong, Verbose, TEXT("[PianoSong] audio resync %.2f -> %.2f s"), Heard, Want);
		}
		Audio->Stop();
		Audio->Play(float(Want));
		AudioStartWorldTime = Now - Want;
		bAudioStarted = true;
		bAudioPaused = false;
	}
}
