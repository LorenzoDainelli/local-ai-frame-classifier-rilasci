import AVFoundation
import CoreMedia
import CoreVideo
import Foundation
import VideoToolbox

let argomenti = CommandLine.arguments

func muori(_ testo: String) -> Never {
    FileHandle.standardError.write((testo + "\n").data(using: .utf8)!)
    exit(2)
}

final class Caso {
    var stato: UInt64
    init(_ seme: UInt64) { stato = seme &* 6364136223846793005 &+ 1442695040888963407 }
    func prossimo() -> Int {
        stato = stato &* 6364136223846793005 &+ 1442695040888963407
        return Int((stato >> 33) & 0xFF)
    }
}

func riempi(_ buffer: CVPixelBuffer, numero: Int, tinta: Int, profondo: Bool, caso: Caso) {
    CVPixelBufferLockBaseAddress(buffer, [])
    defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
    let larga = CVPixelBufferGetWidthOfPlane(buffer, 0)
    let alta = CVPixelBufferGetHeightOfPlane(buffer, 0)
    let righe0 = CVPixelBufferGetBytesPerRowOfPlane(buffer, 0)
    let righe1 = CVPixelBufferGetBytesPerRowOfPlane(buffer, 1)
    let luce = CVPixelBufferGetBaseAddressOfPlane(buffer, 0)!
    let colore = CVPixelBufferGetBaseAddressOfPlane(buffer, 1)!
    let massimo = profondo ? 940 : 235
    let minimo = profondo ? 64 : 16
    for y in 0..<alta {
        for x in 0..<larga {
            var valore = minimo + ((x + numero * 4 + tinta) % larga) * (massimo - minimo) / larga
            if abs(x - (numero * 7) % larga) < 6 { valore = massimo }
            if abs(y - (numero * 3) % alta) < 4 { valore = minimo + (massimo - minimo) / 3 }
            valore += (caso.prossimo() % 9 - 4) * (profondo ? 4 : 1)
            valore = max(minimo, min(massimo, valore))
            if profondo {
                luce.advanced(by: y * righe0 + x * 2).assumingMemoryBound(to: UInt16.self)
                    .pointee = UInt16(valore << 6)
            } else {
                luce.advanced(by: y * righe0 + x).assumingMemoryBound(to: UInt8.self)
                    .pointee = UInt8(valore)
            }
        }
    }
    let centro = profondo ? 512 : 128
    let ampio = profondo ? 300 : 75
    for y in 0..<(alta / 2) {
        for x in 0..<(larga / 2) {
            let cb = centro + (ampio * ((tinta * 3 + x) % 200 - 100)) / 100
            let cr = centro + (ampio * ((tinta * 5 + y + numero) % 200 - 100)) / 100
            if profondo {
                let dove = colore.advanced(by: y * righe1 + x * 4)
                    .assumingMemoryBound(to: UInt16.self)
                dove[0] = UInt16(cb << 6)
                dove[1] = UInt16(cr << 6)
            } else {
                let dove = colore.advanced(by: y * righe1 + x * 2)
                    .assumingMemoryBound(to: UInt8.self)
                dove[0] = UInt8(cb)
                dove[1] = UInt8(cr)
            }
        }
    }
}

func scrivi(percorso: String, secondi: Double, tinta: Int, nota: Double, codec: String) {
    let indirizzo = URL(fileURLWithPath: percorso)
    try? FileManager.default.removeItem(at: indirizzo)
    guard let scrittore = try? AVAssetWriter(outputURL: indirizzo, fileType: .mov) else {
        muori("scrittore")
    }
    let larga = 640
    let alta = 360
    let profondo = codec == "hevc"
    let colori: [String: Any] = profondo ? [
        AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_2020,
        AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_2100_HLG,
        AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_2020,
    ] : [
        AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2,
        AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2,
        AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2,
    ]
    let compressione: [String: Any] = [
        AVVideoExpectedSourceFrameRateKey: 30,
        AVVideoMaxKeyFrameIntervalKey: 30,
        AVVideoAllowFrameReorderingKey: true,
        AVVideoAverageBitRateKey: 6_000_000,
        AVVideoProfileLevelKey: profondo ? (kVTProfileLevel_HEVC_Main10_AutoLevel as String)
            : AVVideoProfileLevelH264HighAutoLevel,
    ]
    let immagini = AVAssetWriterInput(mediaType: .video, outputSettings: [
        AVVideoCodecKey: profondo ? AVVideoCodecType.hevc : AVVideoCodecType.h264,
        AVVideoWidthKey: larga, AVVideoHeightKey: alta,
        AVVideoColorPropertiesKey: colori,
        AVVideoCompressionPropertiesKey: compressione,
    ])
    immagini.expectsMediaDataInRealTime = false
    let formato = profondo ? kCVPixelFormatType_420YpCbCr10BiPlanarVideoRange
        : kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
    let adattatore = AVAssetWriterInputPixelBufferAdaptor(
        assetWriterInput: immagini, sourcePixelBufferAttributes: [
            kCVPixelBufferPixelFormatTypeKey as String: formato,
            kCVPixelBufferWidthKey as String: larga,
            kCVPixelBufferHeightKey as String: alta,
        ])
    scrittore.add(immagini)
    let suono = AVAssetWriterInput(mediaType: .audio, outputSettings: [
        AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: 48000,
        AVNumberOfChannelsKey: 2, AVEncoderBitRateKey: 192_000,
    ])
    suono.expectsMediaDataInRealTime = false
    scrittore.add(suono)
    guard scrittore.startWriting() else { muori("avvio \(String(describing: scrittore.error))") }
    scrittore.startSession(atSourceTime: .zero)

    let quanti = Int((secondi * 30).rounded())
    let campioni = Int((secondi * 48000).rounded())
    var descrizione = AudioStreamBasicDescription(
        mSampleRate: 48000, mFormatID: kAudioFormatLinearPCM,
        mFormatFlags: kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked,
        mBytesPerPacket: 8, mFramesPerPacket: 1, mBytesPerFrame: 8, mChannelsPerFrame: 2,
        mBitsPerChannel: 32, mReserved: 0)
    var formatoSuono: CMAudioFormatDescription?
    CMAudioFormatDescriptionCreate(allocator: nil, asbd: &descrizione, layoutSize: 0, layout: nil,
                                   magicCookieSize: 0, magicCookie: nil, extensions: nil,
                                   formatDescriptionOut: &formatoSuono)
    let gruppo = DispatchGroup()
    let codaImmagini = DispatchQueue(label: "immagini")
    let codaSuono = DispatchQueue(label: "suono")
    var numero = 0
    let caso = Caso(UInt64(tinta + 1))
    gruppo.enter()
    immagini.requestMediaDataWhenReady(on: codaImmagini) {
        while immagini.isReadyForMoreMediaData {
            if numero >= quanti {
                immagini.markAsFinished()
                gruppo.leave()
                return
            }
            guard let piscina = adattatore.pixelBufferPool else { muori("piscina") }
            var buffer: CVPixelBuffer?
            CVPixelBufferPoolCreatePixelBuffer(nil, piscina, &buffer)
            guard let pieno = buffer else { muori("buffer") }
            riempi(pieno, numero: numero, tinta: tinta, profondo: profondo, caso: caso)
            if profondo {
                CVBufferSetAttachment(pieno, kCVImageBufferColorPrimariesKey,
                                      kCVImageBufferColorPrimaries_ITU_R_2020, .shouldPropagate)
                CVBufferSetAttachment(pieno, kCVImageBufferTransferFunctionKey,
                                      kCVImageBufferTransferFunction_ITU_R_2100_HLG,
                                      .shouldPropagate)
                CVBufferSetAttachment(pieno, kCVImageBufferYCbCrMatrixKey,
                                      kCVImageBufferYCbCrMatrix_ITU_R_2020, .shouldPropagate)
            }
            if !adattatore.append(pieno, withPresentationTime: CMTime(value: Int64(numero),
                                                                        timescale: 30)) {
                muori("immagine \(String(describing: scrittore.error))")
            }
            numero += 1
        }
    }
    var fatto = 0
    let rumore = Caso(UInt64(tinta + 1000))
    gruppo.enter()
    suono.requestMediaDataWhenReady(on: codaSuono) {
        while suono.isReadyForMoreMediaData {
            if fatto >= campioni {
                suono.markAsFinished()
                gruppo.leave()
                return
            }
            let quanto = min(1024, campioni - fatto)
            var valori = [Float](repeating: 0, count: quanto * 2)
            for i in 0..<quanto {
                let tempo = Double(fatto + i) / 48000
                let fruscio = Double(rumore.prossimo() - 128) / 128 * 0.05
                valori[2 * i] = Float(0.25 * sin(2 * Double.pi * nota * tempo) + fruscio)
                valori[2 * i + 1] = Float(0.25 * sin(2 * Double.pi * nota * 1.5 * tempo)
                                          - fruscio)
            }
            let byte = quanto * 8
            var blocco: CMBlockBuffer?
            CMBlockBufferCreateWithMemoryBlock(
                allocator: nil, memoryBlock: nil, blockLength: byte, blockAllocator: nil,
                customBlockSource: nil, offsetToData: 0, dataLength: byte, flags: 0,
                blockBufferOut: &blocco)
            valori.withUnsafeBytes { puntatore in
                _ = CMBlockBufferReplaceDataBytes(with: puntatore.baseAddress!,
                                                  blockBuffer: blocco!,
                                                  offsetIntoDestination: 0, dataLength: byte)
            }
            var campione: CMSampleBuffer?
            CMAudioSampleBufferCreateReadyWithPacketDescriptions(
                allocator: nil, dataBuffer: blocco!, formatDescription: formatoSuono!,
                sampleCount: quanto, presentationTimeStamp: CMTime(value: Int64(fatto),
                                                                   timescale: 48000),
                packetDescriptions: nil, sampleBufferOut: &campione)
            if !suono.append(campione!) { muori("suono \(String(describing: scrittore.error))") }
            fatto += quanto
        }
    }
    gruppo.wait()
    let fine = DispatchSemaphore(value: 0)
    scrittore.finishWriting { fine.signal() }
    fine.wait()
    if scrittore.status != .completed { muori("fine \(String(describing: scrittore.error))") }
}

func leggi(percorso: String, cartella: String, profondo: Bool) {
    let indirizzo = URL(fileURLWithPath: percorso)
    let bene = AVURLAsset(url: indirizzo, options: [AVURLAssetPreferPreciseDurationAndTimingKey: true])
    var risposta: [String: Any] = [:]
    guard let traccia = bene.tracks(withMediaType: .video).first else { muori("nessuna traccia") }
    risposta["descrizioni"] = traccia.formatDescriptions.count
    risposta["leggibile"] = bene.isReadable
    risposta["giocabile"] = bene.isPlayable
    risposta["durata"] = CMTimeGetSeconds(bene.duration)
    guard let lettore = try? AVAssetReader(asset: bene) else { muori("lettore") }
    let formato = profondo ? kCVPixelFormatType_420YpCbCr10BiPlanarVideoRange
        : kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
    let uscita = AVAssetReaderTrackOutput(track: traccia, outputSettings: [
        kCVPixelBufferPixelFormatTypeKey as String: formato,
    ])
    uscita.alwaysCopiesSampleData = false
    lettore.add(uscita)
    var uscitaSuono: AVAssetReaderTrackOutput?
    if let suono = bene.tracks(withMediaType: .audio).first {
        let altra = AVAssetReaderTrackOutput(track: suono, outputSettings: [
            AVFormatIDKey: kAudioFormatLinearPCM, AVLinearPCMBitDepthKey: 32,
            AVLinearPCMIsFloatKey: true, AVLinearPCMIsNonInterleaved: false,
            AVLinearPCMIsBigEndianKey: false, AVSampleRateKey: 48000, AVNumberOfChannelsKey: 2,
        ])
        lettore.add(altra)
        uscitaSuono = altra
    }
    guard lettore.startReading() else { muori("lettura \(String(describing: lettore.error))") }
    FileManager.default.createFile(atPath: cartella + "/quadri.bin", contents: nil)
    FileManager.default.createFile(atPath: cartella + "/suono.bin", contents: nil)
    let quadri = FileHandle(forWritingAtPath: cartella + "/quadri.bin")!
    let suoni = FileHandle(forWritingAtPath: cartella + "/suono.bin")!
    var tempi: [Double] = []
    var larga = 0
    var alta = 0
    var campioni = 0
    var primoSuono: Double? = nil
    var finitoImmagini = false
    var finitoSuono = uscitaSuono == nil
    while !(finitoImmagini && finitoSuono) {
        if !finitoImmagini {
            if let campione = uscita.copyNextSampleBuffer(),
               let buffer = CMSampleBufferGetImageBuffer(campione) {
                tempi.append(CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(campione)))
                CVPixelBufferLockBaseAddress(buffer, .readOnly)
                larga = CVPixelBufferGetWidth(buffer)
                alta = CVPixelBufferGetHeight(buffer)
                let passo = profondo ? 2 : 1
                for piano in 0..<2 {
                    let base = CVPixelBufferGetBaseAddressOfPlane(buffer, piano)!
                    let righe = CVPixelBufferGetBytesPerRowOfPlane(buffer, piano)
                    let altezza = CVPixelBufferGetHeightOfPlane(buffer, piano)
                    let utili = CVPixelBufferGetWidthOfPlane(buffer, piano) * passo
                        * (piano == 0 ? 1 : 2)
                    var dati = Data(capacity: utili * altezza)
                    for riga in 0..<altezza {
                        dati.append(base.advanced(by: riga * righe)
                            .assumingMemoryBound(to: UInt8.self), count: utili)
                    }
                    quadri.write(dati)
                }
                CVPixelBufferUnlockBaseAddress(buffer, .readOnly)
            } else {
                finitoImmagini = true
            }
        }
        if !finitoSuono, let altra = uscitaSuono {
            if let campione = altra.copyNextSampleBuffer() {
                if primoSuono == nil {
                    primoSuono = CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(campione))
                }
                if let blocco = CMSampleBufferGetDataBuffer(campione) {
                    let lungo = CMBlockBufferGetDataLength(blocco)
                    var dati = Data(count: lungo)
                    dati.withUnsafeMutableBytes { puntatore in
                        _ = CMBlockBufferCopyDataBytes(blocco, atOffset: 0, dataLength: lungo,
                                                       destination: puntatore.baseAddress!)
                    }
                    suoni.write(dati)
                    campioni += lungo / 8
                }
            } else {
                finitoSuono = true
            }
        }
    }
    quadri.closeFile()
    suoni.closeFile()
    risposta["lettura"] = lettore.status == .completed ? "finita"
        : "ferma: \(String(describing: lettore.error))"
    risposta["tempi"] = tempi
    risposta["larga"] = larga
    risposta["alta"] = alta
    risposta["campioni"] = campioni
    risposta["primo_suono"] = primoSuono ?? 0

    let generatore = AVAssetImageGenerator(asset: bene)
    generatore.requestedTimeToleranceBefore = .zero
    generatore.requestedTimeToleranceAfter = .zero
    var prese: [[String: Any]] = []
    let durata = CMTimeGetSeconds(bene.duration)
    for passo in 0..<24 {
        let quando = CMTime(seconds: durata * Double(passo) / 24, preferredTimescale: 600)
        var vero = CMTime.zero
        do {
            _ = try generatore.copyCGImage(at: quando, actualTime: &vero)
            prese.append(["chiesto": CMTimeGetSeconds(quando), "avuto": CMTimeGetSeconds(vero)])
        } catch {
            prese.append(["chiesto": CMTimeGetSeconds(quando), "errore": "\(error)"])
        }
    }
    risposta["immagini_singole"] = prese

    let oggetto = AVPlayerItem(asset: bene)
    let giocatore = AVPlayer(playerItem: oggetto)
    let limite = Date().addingTimeInterval(30)
    while oggetto.status == .unknown && Date() < limite {
        RunLoop.current.run(until: Date().addingTimeInterval(0.05))
    }
    risposta["giocatore"] = oggetto.status == .readyToPlay ? "pronto"
        : "non pronto: \(String(describing: oggetto.error))"
    giocatore.rate = 4
    let corsa = Date().addingTimeInterval(min(20, durata / 4 + 3))
    while Date() < corsa && CMTimeGetSeconds(giocatore.currentTime()) < durata - 0.1 {
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
    }
    risposta["giocato_fino_a"] = CMTimeGetSeconds(giocatore.currentTime())
    risposta["errore_giocatore"] = oggetto.error.map { "\($0)" } ?? ""
    var registro: [String] = []
    if let errori = oggetto.errorLog() {
        for evento in errori.events {
            registro.append("\(evento.errorStatusCode) \(evento.errorComment ?? "")")
        }
    }
    risposta["registro_errori"] = registro

    let dati = try! JSONSerialization.data(withJSONObject: risposta, options: [.prettyPrinted])
    FileManager.default.createFile(atPath: cartella + "/risposta.json", contents: dati)
}

guard argomenti.count >= 2 else { muori("uso: scrivi|leggi ...") }
switch argomenti[1] {
case "scrivi":
    guard argomenti.count == 7 else { muori("scrivi percorso secondi tinta nota codec") }
    scrivi(percorso: argomenti[2], secondi: Double(argomenti[3])!, tinta: Int(argomenti[4])!,
           nota: Double(argomenti[5])!, codec: argomenti[6])
case "leggi":
    guard argomenti.count == 5 else { muori("leggi percorso cartella profondo") }
    try? FileManager.default.createDirectory(atPath: argomenti[3],
                                             withIntermediateDirectories: true)
    leggi(percorso: argomenti[2], cartella: argomenti[3], profondo: argomenti[4] == "1")
default:
    muori("comando sconosciuto")
}
